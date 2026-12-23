"""Put selected items of a Recycle Bin back where they were deleted from, whoever deleted them.

Nothing starts on its own: the items the user selected are captured on a worker (``core.bin_restore``), a question
names each one's original path, and only a Yes starts the restore. Places of the system and of programs get a second
question that defaults to Cancel. The restore itself is the one Undo uses (``undo_worker.UndoWorker``): every item is
checked again, nothing is overwritten, no payload is deleted, and each result goes into the operation journal.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QWidget

from je_file_tree.core.bin_restore import MAX_ITEMS, REASONS, PutBackCheck, check_items
from je_file_tree.core.formatting import format_count
from je_file_tree.core.operation_journal import OperationJournal, OperationRecord
from je_file_tree.core.protected import Protection, protection_of
from je_file_tree.core.trash_items import TrashItem
from je_file_tree.gui.entry_move_prompt import confirm_entry_move
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.kept_undo import KEPT
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.trash_undo import report_restores
from je_file_tree.gui.undo_worker import OFFER_SECONDS, UndoBatch, UndoEntry, UndoWorker
from je_file_tree.gui.worker_lifecycle import after_threads, queue_worker

_LISTED = 8  # items named in the question itself; all of them are under its details
_REASON = "put_back"


@dataclass(frozen=True, slots=True)
class PutBackHost:
    """What the window lends the bin windows for a restore: its journal and the places it asks about twice."""

    journal: OperationJournal
    places: Sequence[Protection] = ()


class PutBackCheckWorker(QThread):
    """Capture the selected items away from the window; nothing is changed."""

    checked = Signal(object)

    def __init__(self, items: Sequence[TrashItem], parent: QObject) -> None:
        super().__init__(parent)
        self.items, self.cancel_event = tuple(items), threading.Event()

    def cancel(self) -> None:
        """Stop before the next item; a stopped check asks nothing."""
        self.cancel_event.set()

    def run(self) -> None:
        """Look every item up in the system's bin (``core.bin_restore.check_items``)."""
        self.checked.emit(check_items(self.items, cancel=self.cancel_event))


class PutBack(QObject):
    """One restore at a time for a bin contents window, from the selection to the reported result."""

    changed = Signal(str)  # what is going on now, "" when a restore ended or was not wanted
    finished = Signal(object)  # the folders something came back into, after a restore that ran

    def __init__(self, host: PutBackHost, dialog: QWidget) -> None:
        super().__init__(dialog)
        self.host, self.dialog = host, dialog
        self.worker: PutBackCheckWorker | UndoWorker | None = None
        self.closed = False
        self.unreported: UndoBatch | None = None  # ended while the window was closing, which shows it

    @property
    def busy(self) -> bool:
        """Whether items are being checked, asked about or put back."""
        return self.worker is not None

    @property
    def restoring(self) -> bool:
        """Whether an approved restore is waiting or running: its window stays open until it has ended."""
        return isinstance(self.worker, UndoWorker)

    def start(self, items: Sequence[TrashItem]) -> None:
        """Check ``items`` and ask about them; more than ``MAX_ITEMS`` are refused at once."""
        if self.busy or self.closed or not items:
            return
        if len(items) > MAX_ITEMS:
            QMessageBox.information(self.dialog, tr("put_back_title"),
                                    tr("put_back_limit", count=format_count(MAX_ITEMS)))
            return
        worker = PutBackCheckWorker(items, self.dialog)
        worker.checked.connect(lambda check: after_threads((worker,), lambda: self._checked(worker, check), self))
        self.worker = worker
        self.changed.emit(tr("put_back_checking"))
        worker.start()

    def stop(self) -> None:
        """Drop a check, or leave the items a running restore has not started with in the bin."""
        if self.worker is not None:
            self.worker.cancel()

    def _checked(self, worker: PutBackCheckWorker, check: PutBackCheck) -> None:
        if worker is not self.worker:
            return
        # Still busy while the question is open, so nothing else can start beside it.
        approved = not worker.cancel_event.is_set() and not self.closed and self._approved(check)
        self.worker = None
        worker.deleteLater()
        if self.closed:
            return
        if not approved:
            self.changed.emit("")
            return
        self._restore(check)

    def _approved(self, check: PutBackCheck) -> bool:
        """The question that names every item's original path, then the one about protected places."""
        refused = [f"• {_place(item)} — {_reason(reason)}" for item, reason in check.refused]
        if not check.ready:
            _say_refused(self.dialog, refused)
            return False
        paths = [plan.origin.path for _item, plan in check.ready]
        named = [f"• {path}" for path in paths]
        text = tr("put_back_question", count=format_count(len(named)), names=_shortened(named))
        if refused:
            text += "\n\n" + tr("put_back_refused", count=format_count(len(refused)), names=_shortened(refused))
        details = "\n".join([*named, "", *refused]).strip() if max(len(named), len(refused)) > _LISTED else ""
        yes = QMessageBox.StandardButton.Yes
        if confirm_entry_move(self.dialog, tr("put_back_title"), text, action=tr("put_back_action"),
                              details=details) != yes:
            return False
        guarded = [f"• {path} — {tr(f'protected_{found.reason}')}" for path in paths
                   if (found := protection_of(path, self.host.places)) is not None]
        return not guarded or confirm_entry_move(
            self.dialog, tr("protected_title"),
            tr("put_back_protected", count=format_count(len(guarded)), names=_shortened(guarded)), protected=True,
            action=tr("put_back_action"), details="\n".join(guarded) if len(guarded) > _LISTED else "") == yes

    def _restore(self, check: PutBackCheck) -> None:
        batch = uuid.uuid4().hex
        entries = tuple(UndoEntry(plan, OperationRecord.approved_path(
            batch, plan.origin.path, plan.origin.snapshot, _REASON, item.size), None) for item, plan in check.ready)
        worker = UndoWorker(entries, self.host.journal, time.monotonic() + OFFER_SECONDS, int(self.dialog.winId()),
                            self.dialog, reason=_REASON)
        worker.done.connect(lambda result: after_threads((worker,), lambda: self._finished(worker, result), self))
        self.worker = worker
        self.changed.emit(tr("put_back_running"))
        queue_worker(worker, lambda: self.worker is worker and not worker.cancel_event.is_set(), self.dialog,
                     lambda: self._finished(worker, UndoBatch()))

    def _finished(self, worker: UndoWorker, result: UndoBatch) -> None:
        if worker is not self.worker:
            return
        self.worker = None
        worker.deleteLater()
        _forget(result)
        if self.closed:
            self.unreported = result
            return
        self.changed.emit(done_text(result))
        report_restores(result, self.dialog)
        self.finished.emit(folders_of(result))

    def shutdown(self, *, wait: bool = True) -> None:
        """Start nothing more; with ``wait``, join the native call and keep its result for the window to show."""
        self.closed = True
        self.stop()
        if wait and self.worker is not None:
            worker, self.worker = self.worker, None
            wait_for(worker)
            if isinstance(worker, UndoWorker) and worker.result is not None:
                _forget(worker.result)
                self.unreported = worker.result


def _say_refused(parent: QWidget, refused: Sequence[str]) -> None:
    """Say why none of the selected items can go back."""
    message = QMessageBox(QMessageBox.Icon.Information, tr("put_back_title"), "", QMessageBox.StandardButton.Ok, parent)
    message.setTextFormat(Qt.TextFormat.PlainText)
    message.setText(tr("put_back_refused", count=format_count(len(refused)), names=_shortened(refused)))
    if len(refused) > _LISTED:
        message.setDetailedText("\n".join(refused))
    try:
        message.exec()
    finally:
        message.deleteLater()


def done_text(result: UndoBatch) -> str:
    """How many items came back and how many did not; empty when nothing was started."""
    if not result.results:
        return ""
    restored = sum(item.restored for item in result.results)
    return tr("put_back_done", restored=format_count(restored), failed=format_count(len(result.results) - restored))


def folders_of(result: UndoBatch) -> list[str]:
    """The folders something came back into."""
    return sorted({os.path.dirname(item.source) for item in result.results if item.restored})


def _forget(result: UndoBatch) -> None:
    """*Recent actions* no longer offers an item that is back."""
    KEPT.forget_trashed(item.trashed for item in result.results if item.restored)


def _shortened(lines: Sequence[str]) -> str:
    more = [tr("trash_more", count=format_count(len(lines) - _LISTED))] if len(lines) > _LISTED else []
    return "\n".join([*lines[:_LISTED], *more])


def _place(item: TrashItem) -> str:
    return item.original or item.name


def _reason(reason: str) -> str:
    return tr(f"put_back_reason_{reason}") if reason in REASONS else reason
