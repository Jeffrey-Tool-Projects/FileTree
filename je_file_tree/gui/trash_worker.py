"""Validate and move an approved batch without blocking Qt's event loop."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import shutil
import threading
import time
import uuid

from PySide6.QtCore import QObject, QThread, Signal

from je_file_tree.core.analysis import AnalysisCancelledError, Summary, summarise
from je_file_tree.core.hard_links import HardLinkPlan, plan_hard_links
from je_file_tree.core.node import Node
from je_file_tree.core.copy_approval import CopyApproval, redirect_copy
from je_file_tree.core.no_replace import anchored_directory
from je_file_tree.core.verified_copy import verify_copy
from je_file_tree.core.lock_holders import find_holders
from je_file_tree.core.operations import move_batch, summarise_moves, validate_tree
from je_file_tree.core.recurring import ProposalContext
from je_file_tree.core.operations import MoveReceipt, MoveResult
from je_file_tree.core.windows_trash import recycle_reason
from je_file_tree.core.operation_journal import (
    BatchObservation, JournalApproval, JournalBatch, OperationOutcome, OperationRecord,
)
from je_file_tree.core.snapshot import stat_snapshot, unpack_snapshot
from je_file_tree.core.duplicates import DuplicateGroup
from je_file_tree.core.duplicate_decisions import check_group
from je_file_tree.core.protected import Protection
from je_file_tree.core.savings import Savings
from je_file_tree.core.trash_restore import TrashOrigin, capture_origin
from je_file_tree.gui import file_actions
from je_file_tree.gui.undo_worker import UndoEntry, prepare_undo


class TrashWorker(QThread):
    """Emit one MoveResult after a confirmed batch; cancellation is checked between entries."""

    done = Signal(object)
    progressed = Signal(int)  # entries handed to the system so far, moved or not

    def __init__(self, root: Node, nodes: list[Node], places: list[Protection],
                 approvals: dict[Node, Protection | None], parent: QObject | None = None, *,
                 decisions: list[DuplicateGroup] | None = None, audit: JournalApproval | None = None) -> None:
        super().__init__(parent)
        self._root = root
        self._nodes = nodes
        self.nodes = nodes  # what this batch moves, for telling the user when they ask for it again
        self._places = places
        self._approvals = approvals
        self._cancel = threading.Event()
        self._summary_cancel = threading.Event()
        self.summary_now = time.time()
        self.removed_summary: Summary | None = None
        self.counted_plan: HardLinkPlan | None = None
        self._decisions = decisions or []
        self.whole_similar: list[list[Node]] = []  # similar groups selected entirely: refused, never thinned
        self._audit = _AuditBatch(audit, self._cancel)
        self.copy_approval: CopyApproval | None = None
        self.proposal_context: ProposalContext | None = None
        self.proposal_check: Callable[[], str | None] | None = None
        self._copy_errors: list[tuple[str, str, str, str]] = []
        self.result: MoveResult | None = None
        self.reviewed_estimate: Savings | None = None
        self.allow_undo = False
        self.undo_entries: list[UndoEntry] = []
        self._handled = 0
        self.undo_errors: list[tuple[str, str]] = []
        self._origins: dict[str, TrashOrigin] = {}
        self._origin_errors: dict[str, str] = {}
        self._paths = {node.path: node for node in nodes}

    @property
    def observation(self) -> BatchObservation | None:
        return self._audit.observation

    def cancel(self, *, discard_results: bool = False) -> None:
        """Skip remaining moves; closing may also discard view statistics, retaining actual outcomes."""
        self._cancel.set()
        if discard_results:
            self._summary_cancel.set()

    def run(self) -> None:
        """Thread body; the GUI changes its model only after receiving the result."""
        self._audit.retryable = not (self.copy_approval or self.proposal_context or self._decisions)
        if self._audit.begin(self._nodes):
            before = _free(self._root) if self._audit.approval else None
            result = self._move_checked()
            after = _free(self._root) if self._audit.approval else None
            estimate = self.reviewed_estimate.recoverable_max if self.reviewed_estimate else None
            self._audit.observation = BatchObservation(estimate, before, after)
            self._audit.finish(result)
        else:
            result = MoveResult(skipped=[(node, "journal") for node in self._nodes],
                                parents=[node.parent for node in self._nodes if node.parent is not None])
        result.journal_errors.extend(self._audit.errors)
        result.copy_errors.extend(self._copy_errors)
        self._prepare_undo(result)
        self._prepare_statistics(result)
        for node in result.failed:
            if self._cancel.is_set():
                break
            result.holders[node] = find_holders(node, cancel=self._cancel)
        self.result = result
        result.summary = summarise_moves(result)
        self.done.emit(result)

    def _prepare_statistics(self, result: MoveResult) -> None:
        """Read captured moved subtrees, leaving parent links untouched until GUI delivery.

        The old two GUI traversals took 245–248 ms for 200,000 recorded files (2026-10-16).
        This preparation stays on the owned operation thread and reads no source paths.
        """
        if not result.moved:
            return
        removed = Node("", True, children=result.moved)
        try:
            self.removed_summary = summarise(removed, limit=0, now=self.summary_now, cancel=self._summary_cancel)
        except AnalysisCancelledError:
            # Closing needs actual operation outcomes/errors, but no further list statistics.
            return
        if self._root.accounting is not None:  # counting hard links: a remaining name may count again
            self.counted_plan = plan_hard_links(self._root, cancel=self._summary_cancel, without=result.moved)

    def _move_checked(self) -> MoveResult:
        if self.proposal_context is not None and validate_tree(self._root, cancel=self._cancel) is not None:
            return MoveResult(skipped=[(node, "proposal_changed") for node in self._nodes],
                              parents=[node.parent for node in self._nodes if node.parent is not None])
        remaining = set(self._nodes)
        result = MoveResult()
        for files in self.whole_similar:  # FileTree never picks which similar copy survives
            selected = [node for node in files if node in remaining]
            if len(selected) == len(files):
                result.skipped.extend((node, "similar_whole_group") for node in selected)
                result.parents.extend(node.parent for node in selected if node.parent is not None)
                remaining.difference_update(selected)
        for group in self._decisions:
            selected = [node for node in group.files if node in remaining]
            if not selected:
                continue
            reason = ("duplicate_keep" if group.kept in remaining else
                      check_group(group, self._root, places=self._places, cancel=self._cancel, rehash=True))
            if reason is not None:
                result.skipped.extend((node, reason) for node in selected)
                result.parents.extend(node.parent for node in selected if node.parent is not None)
            else:
                _merge(result, self._move(selected))
            remaining.difference_update(selected)
        _merge(result, self._move([node for node in self._nodes if node in remaining]))
        return result

    def _move(self, nodes: list[Node]) -> MoveResult:
        return move_batch(self._root, nodes, self._copy_move, places=self._places,
                          approved=self._approvals, cancel=self._cancel,
                          before_move=self._before_move)

    def _before_move(self, node: Node) -> str | None:
        context = self.proposal_context
        if context is not None and not context.prepared_at <= time.time() < context.expires_at:
            return "proposal_expired"
        if self.proposal_check is not None:
            status = self.proposal_check()
            if status is not None:
                return "proposal_expired" if status == "expired" else "proposal_changed"
        return recycle_reason(node, self._cancel)

    def _copy_move(self, path: str) -> MoveReceipt:
        approval = self.copy_approval
        if approval is None:
            return self._trash_move(path)
        proof = next((entry for entry in approval.proofs if entry.item.source == path), None)
        if proof is None or not approval.matches(self._root, self._nodes):
            self._copy_errors.append((path, "", "verify", "Copy approval does not match the selected source"))
            self._cancel.set()
            return MoveReceipt(False)
        phase, receipt = "verify", MoveReceipt(False)
        try:
            with (anchored_directory(proof.item.ancestors), anchored_directory(proof.destination)):
                verify_copy(proof, cancel=self._cancel)
                receipt = self._trash_move(path)
                if receipt.success and approval.redirect:
                    phase = "redirect"
                    redirect_copy(proof)
        except (OSError, ValueError) as exc:
            self._copy_errors.append((path, proof.item.destination, phase, str(exc)))
            self._cancel.set()
        return receipt

    def _trash_move(self, path: str) -> MoveReceipt:
        if self.allow_undo and self._audit.approval is not None:
            try:
                snapshot = self._paths[path].snapshot
                if snapshot is None:
                    raise ValueError("Undo source has no captured scan identity")
                self._origins[path] = capture_origin(path, snapshot)
            except (OSError, ValueError) as exc:
                self._origin_errors[path] = str(exc)
        try:
            return self._audit.move(path)
        finally:
            self._handled += 1
            self.progressed.emit(self._handled)

    def _prepare_undo(self, result: MoveResult) -> None:
        if not self.allow_undo or self._audit.approval is None:
            return
        for node in result.moved:
            path = node.path  # Nodes are still attached until the GUI receives the completed result.
            if path not in self._origins:
                self.undo_errors.append((path, self._origin_errors.get(path, "Undo origin capture unavailable")))
                continue
            try:
                plan = prepare_undo(self._origins[path], result.destinations.get(node), self._cancel)
                self.undo_entries.append(UndoEntry(plan, self._audit.events[path], node.parent))
            except (OSError, ValueError) as exc:
                self.undo_errors.append((path, str(exc)))


def _free(root: Node) -> int | None:
    """Compare the scanned root volume only while the observed physical root still matches."""
    path = root.path
    if path is None or root.snapshot is None or root.is_link:
        return None
    try:
        expected = unpack_snapshot(root.snapshot).identity
        if not all(expected) or unpack_snapshot(stat_snapshot(path)).identity != expected:
            return None
        free = shutil.disk_usage(path).free
        return free if unpack_snapshot(stat_snapshot(path)).identity == expected else None
    except (OSError, ValueError):
        return None


def _merge(target: MoveResult, source: MoveResult) -> None:
    target.moved.extend(source.moved)
    target.skipped.extend(source.skipped)
    target.failed.extend(source.failed)
    target.parents.extend(node for node in source.parents if node not in target.parents)
    target.destinations.update(source.destinations)


class _AuditBatch:
    def __init__(self, approval: JournalApproval | None, cancel: threading.Event) -> None:
        self.approval, self.cancel = approval, cancel
        self.events: dict[str, OperationRecord] = {}
        self.recorded: set[str] = set()
        self.errors: list[str] = []
        self._outcomes = JournalBatch(approval.journal) if approval is not None else None
        self._waiting: list[str] = []  # paths whose outcome waits in ``_outcomes``
        self._failures: dict[str, str] = {}
        self.retryable = False
        self.observation: BatchObservation | None = None

    def begin(self, nodes: list[Node]) -> bool:
        if self.approval is None:
            return True
        batch = uuid.uuid4().hex
        for node in nodes:
            event = OperationRecord.approved(batch, node, self.approval.reasons.get(node, "manual"))
            origins = self.approval.origins.get(node, ())
            self.events[node.path] = replace(event, retryable=self.retryable, origins=origins)
        return self._append(list(self.events.values()))

    def move(self, path: str) -> MoveReceipt:
        try:
            raw = file_actions.trash_receipt(path)
        except OSError as error:
            self._failures[path] = f"{type(error).__name__} ({error.errno})"
            raw = False
        receipt = raw if isinstance(raw, MoveReceipt) else MoveReceipt(bool(raw))
        if self._outcomes is not None:
            outcome = OperationOutcome("moved" if receipt.success else "failed", self._failures.get(path, ""),
                                       receipt.destination)
            self._waiting.append(path)
            if not self._note(self._outcomes.add([self.events[path].finished(outcome)])):
                self.cancel.set()  # Preserve the observed result, but stop any remaining moves.
        return receipt

    def _note(self, written: bool) -> bool:
        """After a batch write: what waited is recorded, or the failure is kept; ``written`` is returned."""
        if self._outcomes is not None and not self._outcomes.waiting:  # a write happened (or nothing waits)
            if written:
                self.recorded.update(self._waiting)
            else:
                self.errors.extend(self._outcomes.errors[-1:])
            self._waiting = []
        return written

    def finish(self, result: MoveResult) -> None:
        if self.approval is None or self._outcomes is None:
            return
        if self._outcomes.waiting:
            self._note(self._outcomes.flush())
        outcomes = {node.path: OperationOutcome("moved", destination=result.destinations.get(node))
                    for node in result.moved}
        outcomes.update((node.path, OperationOutcome("failed", self._failures.get(node.path, "")))
                        for node in result.failed)
        outcomes.update((node.path, OperationOutcome("skipped", reason)) for node, reason in result.skipped)
        pending = [record.finished(outcomes[path]) for path, record in self.events.items()
                   if path not in self.recorded and path in outcomes]
        if not self.errors and outcomes:
            # One row holds the batch measurements even if every item was already flushed.
            if not pending:
                path = next(iter(outcomes))
                pending.append(self.events[path].finished(outcomes[path]))
            pending[0] = replace(pending[0], observation=self.observation)
        self._append(pending)

    def _append(self, records: list[OperationRecord]) -> bool:
        try:
            self.approval.journal.append(records)
        except (OSError, ValueError) as error:
            self.errors.append(str(error))
            return False
        return True
