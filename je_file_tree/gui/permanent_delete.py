"""The question, worker and report of *Delete permanently*.

``MainWindow.delete_permanently`` is the only caller: it asks with ``confirm_permanent_delete``
every time and is the only place that creates a ``PermanentDeleteWorker``. Nothing here picks
entries; the worker deletes exactly the approved ones through ``core.permanent_delete``.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import QCheckBox, QMessageBox, QWidget

from je_file_tree.core.analysis import AnalysisCancelledError, Summary, summarise
from je_file_tree.core.hard_links import HardLinkPlan, plan_hard_links
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.operation_journal import JournalBatch, OperationJournal, OperationOutcome, OperationRecord
from je_file_tree.core.permanent_delete import PENDING, Approval, DeleteResult, delete_entries
from je_file_tree.core.protected import Protection
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.gui.entry_report import EntryReportDialog
from je_file_tree.gui import notices
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.entry_move_prompt import name_answers
from je_file_tree.gui.lazy_details import set_lazy_details
from je_file_tree.gui.strings import EN
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.text_scale import text_scale

LISTED = 8  # entries named in the collapsed question
_PREVIEW_CHARS = 120  # Long paths otherwise push the confirmation buttons below the screen.
JOURNAL_REASON = "permanent_delete"
READ_ONLY_REASON = "permanent_delete_read_only"  # the user also allowed read-only entries
_READ_ONLY = 0x1  # FILE_ATTRIBUTE_READONLY


@dataclass(slots=True)
class ReadOnlyChoice:
    """The question's "also delete read-only entries" box: whether it is shown, and whether it was ticked."""

    offered: bool
    allowed: bool = False


def offers_read_only(nodes: Sequence[Node]) -> bool:
    """Whether the question offers the read-only box: on Windows, for a folder or a read-only entry.

    A folder's contents are not walked here (that is a worker's job); it may hold read-only files.
    """
    if os.name != "nt":
        return False  # removing a name elsewhere does not depend on the entry's own permissions
    return any((node.is_dir and not node.is_link) or (node.snapshot is not None
               and unpack_snapshot(node.snapshot).attributes & _READ_ONLY) for node in nodes)


@dataclass(frozen=True, slots=True)
class PermanentQuestion:
    """The warning and, for long selections, the full list built on first expansion or copy."""

    summary: str
    details: Callable[[], str] | None = None


def confirm_permanent_delete(parent: QWidget, title: str, question: PermanentQuestion,
                             read_only: ReadOnlyChoice | None = None) -> QMessageBox.StandardButton:
    """Ask Yes/No in plain text; No is the default, and Escape or closing the box answer No.

    With an offered ``read_only`` choice the box also shows "Also delete read-only entries", never
    ticked beforehand; ``read_only.allowed`` is True only when it was ticked and the answer was Yes.
    """
    dialog = QMessageBox(QMessageBox.Icon.Warning, title, "",
                         QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, parent)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(question.summary)
    if question.details is not None:
        set_lazy_details(dialog, question.details)
    name_answers(dialog, tr("answer_delete_permanently"), reversible=False)
    box = None
    if read_only is not None and read_only.offered:
        box = QCheckBox(tr("permanent_read_only_box"))
        box.setToolTip(tr("permanent_read_only_tip"))
        dialog.setCheckBox(box)
    try:
        answer = QMessageBox.StandardButton(dialog.exec())
        if read_only is not None:
            read_only.allowed = box is not None and box.isChecked() and answer == QMessageBox.StandardButton.Yes
        return answer if answer == QMessageBox.StandardButton.Yes else QMessageBox.StandardButton.No
    finally:
        dialog.deleteLater()


def _preview(value: str) -> str:
    width = _PREVIEW_CHARS if value.isascii() else _PREVIEW_CHARS // 2
    limit = round(width / max(1, text_scale()))
    if len(value) <= limit:
        return value
    head = limit // 3
    return value[:head] + "…" + value[-(limit - head - 1):]


def permanent_question(nodes: Sequence[Node], unit: str) -> PermanentQuestion:
    """Keep paths and sizes fixed even if a background operation updates nodes before expansion."""
    size = format_size(sum(node.size for node in nodes), unit)
    ordered = [(node.path or node.name, node.size) for node in sorted(nodes, key=lambda node: node.size, reverse=True)]
    # Larger text takes both more width and more height in the fixed-size message box.
    listed = min(LISTED, int(LISTED / text_scale() ** 2))
    preview = [(_preview(path), amount) for path, amount in ordered[:listed]]

    def line(path: str, amount: int) -> str:
        return f"• {path} ({format_size(amount, unit)})"

    def full_list() -> str:
        return "\n".join(line(path, amount) for path, amount in ordered)

    if len(nodes) == 1:
        text = tr("permanent_confirm", name=_preview(nodes[0].name), size=size, path=preview[0][0])
    else:
        lines = [line(path, amount) for path, amount in preview]
        if len(ordered) > listed:
            lines.append(tr("trash_more", count=format_count(len(ordered) - listed)))
        text = tr("permanent_confirm_many", count=format_count(len(nodes)), size=size, names="\n".join(lines))
    if any(node.is_dir and not node.is_link for node in nodes):
        text += "\n\n" + tr("permanent_confirm_folders")
    return PermanentQuestion(text, full_list if preview != ordered else None)


def refuse_managed(parent: QWidget, nodes: Sequence[Node]) -> None:
    """Explain, before any question, that Windows-managed entries are never deleted by FileTree."""
    lines = [f"• {node.path}" for node in nodes[:LISTED]]
    if len(nodes) > LISTED:
        lines.append(tr("trash_more", count=format_count(len(nodes) - LISTED)))
    notice = QMessageBox(QMessageBox.Icon.Warning, tr("permanent_title"), "", QMessageBox.StandardButton.Ok, parent)
    notice.setTextFormat(Qt.TextFormat.PlainText)
    notice.setText(tr("permanent_managed", names="\n".join(lines)))
    notice.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    notices.present(notice)  # it asks nothing: the window stays usable


def reason_text(reason: str) -> str:
    """The translated explanation of a refusal reason key (an unknown key is shown as it is)."""
    key = f"permanent_skip_{reason}"
    return tr(key) if key in EN else reason


def report_rows(result: DeleteResult) -> list[tuple[str, str]]:
    """Every entry left in place or not deleted, with why, in the order it happened."""
    rows = [(path, reason_text(reason)) for path, reason in result.refused]
    rows.extend((path, tr("permanent_pending") if detail == PENDING else tr("permanent_failed", reason=detail))
                for path, detail in result.failed)
    return rows


def report_summary(result: DeleteResult, unit: str) -> str:
    """One line: what was deleted and how many entries were left or failed."""
    return tr("permanent_done", removed=format_count(result.removed_entries),
              size=format_size(result.removed_bytes, unit), refused=format_count(len(result.refused)),
              failed=format_count(len(result.failed)))


class PermanentReportModel(_TableModel[tuple[str, str]]):
    """Paths and reasons as plain text, with no file-operation roles."""

    def build_columns(self) -> Sequence[Column[tuple[str, str]]]:
        """Full path and the reason it is still there."""
        return (Column("column_path", lambda row: row[0], lambda row: row[0]),
                Column("column_problem", lambda row: row[1], lambda row: row[1]))


class PermanentReportDialog(EntryReportDialog):
    """Read-only list of everything left in place or not deleted; closing it approves nothing."""

    def __init__(self, rows: Sequence[tuple[str, str]], summary: str, parent: QWidget | None = None) -> None:
        model = PermanentReportModel()
        model.set_rows(rows)
        super().__init__(model, tr("permanent_report_title"), summary, parent)


class PermanentDeleteWorker(QThread):
    """Delete one approved batch off the GUI thread; cancellation is checked between entries."""

    progressed = Signal(int)
    done = Signal(object)

    def __init__(self, root: Node, nodes: list[Node], places: list[Protection],
                 approvals: dict[Node, Protection | None], journal: OperationJournal | None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.root, self.nodes = root, nodes
        self._places, self._approvals, self._journal = places, approvals, journal
        self._cancel = threading.Event()
        self._summary_cancel = threading.Event()
        self._events: dict[Node, OperationRecord] = {}
        self._outcomes: JournalBatch | None = None  # outcome records waiting to be written together
        self.summary_now = time.time()
        self.read_only = False  # the user ticked "also delete read-only entries" in the question
        self.removed_summary: Summary | None = None
        self.counted_plan: HardLinkPlan | None = None
        self.journal_errors: list[str] = []
        self.result: DeleteResult | None = None

    @property
    def cancelled(self) -> bool:
        """Whether stopping was asked for."""
        return self._cancel.is_set()

    def cancel(self, *, discard_results: bool = False) -> None:
        """Stop after the entry being removed; closing may also skip the view statistics."""
        self._cancel.set()
        if discard_results:
            self._summary_cancel.set()

    def run(self) -> None:
        """Thread body: record the approval, delete, record each outcome; the GUI updates on ``done``."""
        if self._record_approval():
            approval = Approval(self._approvals, read_only=self.read_only)
            result = delete_entries(self.root, self.nodes, places=self._places, approved=approval,
                                    cancel=self._cancel, progress=self.progressed.emit, finished=self._record)
            if self._outcomes is not None and not self._outcomes.flush():
                self.journal_errors.extend(self._outcomes.errors[-1:])
        else:
            result = DeleteResult(refused=[(node.path, "journal") for node in self.nodes],
                                  parents=[node.parent for node in self.nodes if node.parent is not None])
        self._prepare_statistics(result)
        self.result = result
        self.done.emit(result)

    def _record_approval(self) -> bool:
        if self._journal is None:
            return True
        batch = uuid.uuid4().hex
        reason = READ_ONLY_REASON if self.read_only else JOURNAL_REASON
        self._events = {node: OperationRecord.approved(batch, node, reason) for node in self.nodes}
        self._outcomes = JournalBatch(self._journal)
        return self._append(list(self._events.values()))

    def _record(self, node: Node, status: str, detail: str) -> None:
        """Note one approved entry's outcome; outcomes are written together (``JournalBatch``)."""
        event = self._events.get(node)
        if self._outcomes is not None and event is not None and not self._outcomes.add(
                [event.finished(OperationOutcome(status, detail))]):
            self.journal_errors.extend(self._outcomes.errors[-1:])
            self._cancel.set()  # keep what happened, but delete nothing more without a record

    def _append(self, records: list[OperationRecord]) -> bool:
        try:
            self._journal.append(records)
        except (OSError, ValueError) as error:
            self.journal_errors.append(str(error))
            return False
        return True

    def _prepare_statistics(self, result: DeleteResult) -> None:
        """Totals of the removed subtrees for the view, read here so the GUI thread need not walk them."""
        if not result.removed:
            return
        try:
            self.removed_summary = summarise(Node("", True, children=result.removed), limit=0,
                                             now=self.summary_now, cancel=self._summary_cancel)
        except AnalysisCancelledError:
            return  # closing: the outcome is kept, the view statistics are not needed
        if self.root.accounting is not None:  # counting hard links: a remaining name may count again
            self.counted_plan = plan_hard_links(self.root, cancel=self._summary_cancel, without=result.removed)
