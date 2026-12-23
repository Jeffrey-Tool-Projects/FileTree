"""Two-question Windows drive and reviewed freedesktop volume OS-bin emptying."""

from __future__ import annotations

import re
import sys
import threading

from PySide6.QtCore import QStorageInfo, QThread, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.bin_empty import BinEmptyPlan, empty_posix_bin, prepare_bin_empty
from je_file_tree.core.finder_bin import (MAX_ROOTS, FinderEmptyPlan, empty_finder_bin, prepare_finder_empty)
from je_file_tree.core.trash_size import TrashUsage, empty_windows_bin
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.entry_move_prompt import name_answers
from je_file_tree.gui.put_back import PutBackHost
from je_file_tree.gui.trash_view import TrashContentsDialog
from je_file_tree.gui.undo_worker import UndoBatch
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.worker_lifecycle import after_threads, queue_worker, retire_worker
from je_file_tree.gui.volumes import Volume, VolumesDialog


def ask_bin(parent: QWidget | None, title: str, message: str, buttons: QMessageBox.StandardButton,
            default: QMessageBox.StandardButton) -> int:
    """Show literal scope paths even when filesystem names resemble rich text."""
    box = QMessageBox(QMessageBox.Icon.Question, title, message, buttons, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setDefaultButton(default)
    if buttons == QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No:
        name_answers(box, tr("answer_empty_bin"), reversible=False)
    return box.exec()


def finder_roots() -> tuple[str, ...]:
    """Read every native mounted root; omitted/unavailable volumes forbid global Finder approval."""
    storages = QStorageInfo.mountedVolumes()
    if not storages or len(storages) > MAX_ROOTS:
        raise ValueError("Finder-wide approval requires a complete bounded mounted-volume inventory")
    roots = []
    for storage in storages:
        storage.refresh()
        if not storage.isValid() or not storage.isReady():
            raise ValueError("A mounted volume is unavailable; global Finder Trash cannot be approved")
        roots.append(storage.rootPath())
    return tuple(sorted(set(roots)))


class BinApprovalWorker(QThread):
    """Capture complete recognized Linux scopes on an owned cancellable thread."""

    completed = Signal(object, str)

    def __init__(self, root: str, parent: QWidget, *, finder: bool = False) -> None:
        super().__init__(parent)
        self.root, self.cancel = root, threading.Event()
        self.finder = finder

    def run(self) -> None:
        """Return the captured plan or a plain error; cancellation suppresses approval."""
        try:
            plan = (prepare_finder_empty(finder_roots, cancel=self.cancel) if self.finder else
                    prepare_bin_empty(self.root, cancel=self.cancel))
            reason = "" if plan is None or plan.usage.complete else plan.usage.error
        except (OSError, ValueError) as error:
            plan, reason = None, str(error)
        if not self.cancel.is_set():
            self.completed.emit(plan, reason)


class EmptyBinWorker(QThread):
    """Call only the native, approved single-drive API; do not terminate permanent operations midway."""

    completed = Signal(str)

    def __init__(self, root: str, approved: TrashUsage | BinEmptyPlan | FinderEmptyPlan, parent: QWidget) -> None:
        super().__init__(parent)
        self.root, self.approved = root, approved
        self.reason = ""

    def run(self) -> None:
        """Recheck approved totals and report native errors, including partial emptying."""
        self.reason = self._empty()
        self.completed.emit(self.reason)

    def _empty(self) -> str:
        try:
            if isinstance(self.approved, FinderEmptyPlan):
                empty_finder_bin(self.approved, finder_roots)
            elif isinstance(self.approved, BinEmptyPlan):
                result = empty_posix_bin(self.approved)
                if result.failures:
                    return tr("bin_partial", count=format_count(result.removed), reason="; ".join(result.failures))
            else:
                empty_windows_bin(self.root, self.approved)
        except (OSError, ValueError) as error:
            return str(error)
        return ""


class BinDialog(VolumesDialog):
    """Current bin metadata and two-question Windows/Linux scopes or Finder-wide emptying."""

    emptied = Signal(str)
    restored = Signal(object)  # the folders items of a bin came back into (``gui/put_back.py``)
    records_forecast = False

    def __init__(self, unit: str, parent: QWidget | None = None, *, host: PutBackHost | None = None) -> None:
        super().__init__(unit, parent)
        self._host = host
        self._empty_worker: EmptyBinWorker | None = None
        self._approval_worker: BinApprovalWorker | None = None
        self.last_error = ""
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.setWindowTitle(tr("action_bins"))
        self.hint.setText(tr("bin_hint"))
        self.empty_button = QPushButton(tr("bin_finder_empty") if sys.platform == "darwin" else tr("bin_empty"))
        self.empty_button.setEnabled(False)
        self.empty_button.setVisible(sys.platform in ("win32", "darwin") or sys.platform.startswith("linux"))
        self.empty_button.clicked.connect(self.empty_selected)
        self.contents_button = QPushButton(tr("trash_view_show"))
        self.contents_button.setToolTip(tr("trash_view_show_tip"))
        self.contents_button.clicked.connect(self.show_contents)
        self.body.insertWidget(self.body.count() - 1, DialogRow(self.contents_button, self.empty_button))
        self.contents: TrashContentsDialog | None = None
        self.view.selectionModel().currentChanged.connect(self._buttons)

    def _show(self, rows: list[Volume], count: int) -> None:
        super()._show(rows, count)
        if not self._closed and not self.worker.cancel.is_set():
            self._buttons()
            if self.last_error:
                self.status.setText(tr("bin_failed", reason=self.last_error))
                self.status.setTextFormat(Qt.TextFormat.PlainText)

    def _selected(self) -> Volume | None:
        row = self.view.currentIndex().data(Qt.ItemDataRole.UserRole)
        return row if isinstance(row, Volume) else None

    def _buttons(self) -> None:
        row = self._selected()
        finder = sys.platform == "darwin"
        platform = (finder or sys.platform.startswith("linux") or sys.platform == "win32" and row is not None
                    and re.fullmatch(r"[A-Za-z]:[/\\]", row.root) is not None)
        enabled = (platform and not self.emptying and not self.putting_back
                   and not self.worker.cancel.is_set()
                   and (finder or row is not None and row.trash.complete and row.trash.count > 0)
                   and not self._closed)
        self.empty_button.setEnabled(enabled)

    @property
    def emptying(self) -> bool:
        """Whether a bin is being emptied or captured for the question about it."""
        return self._empty_worker is not None or self._approval_worker is not None

    @property
    def putting_back(self) -> bool:
        """Whether items are being checked or put back in the contents window."""
        return self.contents is not None and self.contents.put_back is not None and self.contents.put_back.busy

    @property
    def unreported(self) -> UndoBatch | None:
        """What a restore did that ended while the window was closing."""
        return self.contents.put_back.unreported if self.contents is not None and self.contents.put_back else None

    def show_contents(self) -> None:
        """Open the selected drive's bin as a list beside this window (``gui/trash_view.py``)."""
        roots = [row.root for row in self.model.rows()]
        selected = self._selected()
        if self.contents is None:
            self.contents = TrashContentsDialog(roots, selected.root if selected else None, self.model.unit, self,
                                                 host=self._host)
            if self.contents.put_back is not None:
                self.contents.put_back.changed.connect(lambda _text: self._buttons())
                self.contents.restored.connect(self._put_back)
            self.contents.finished.connect(lambda _result: setattr(self, "contents", None))
        self.contents.setEnabled(not self.emptying)
        self.contents.show()
        self.contents.raise_()

    def _put_back(self, folders: list[str]) -> None:
        """Items left a bin: read the totals again and tell the window what came back where."""
        self.restored.emit(folders)
        self.refresh()

    def _lock_contents(self, locked: bool) -> None:
        """No restore beside an emptying; what was emptied is gone from the list afterwards."""
        if self.contents is not None:
            self.contents.setEnabled(not locked)
            if not locked:
                self.contents.refresh()

    def empty_selected(self) -> None:
        """Ask twice with the current drive/size/count and irreversibility before starting deletion."""
        self._buttons()
        row = self._selected()
        if not self.empty_button.isEnabled():
            return
        finder = sys.platform == "darwin"
        root = tr("bin_finder_all") if finder else row.root
        if finder or sys.platform.startswith("linux"):
            worker = BinApprovalWorker(root, self, finder=finder)
            worker.completed.connect(lambda plan, reason: after_threads(
                (worker,), lambda: self._approval_finished(worker, plan, reason), self))
            self._approval_worker = worker
            self._lock_contents(True)
            self.empty_button.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.cards.setEnabled(False)
            self.status.setText(tr("bin_preparing", root=root))
            queue_worker(worker, lambda: not self._closed and self._approval_worker is worker
                         and not worker.cancel.is_set(), self)
            return
        self._confirm(root, row.trash, root)

    def _approval_finished(self, worker: BinApprovalWorker, plan: BinEmptyPlan | FinderEmptyPlan | None,
                           reason: str) -> None:
        if worker is not self._approval_worker:
            return
        self._approval_worker = None
        worker.deleteLater()
        if self._closed:
            return
        self.cards.setEnabled(True)
        self._lock_contents(False)
        self.stop_button.setEnabled(False)
        self._buttons()
        if worker.cancel.is_set():
            return
        if reason or plan is None or not plan.usage.complete or plan.usage.count <= 0:
            self.last_error = reason or tr("bin_no_approval")
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setText(tr("bin_failed", reason=self.last_error))
            return
        if isinstance(plan, FinderEmptyPlan):
            scope = "\n".join(entry.directory for entry in plan.scopes)
            self._confirm(tr("bin_finder_all"), plan, scope)
        else:
            scope = "\n".join(f"{entry.directory}/files\n{entry.directory}/info" for entry in plan.scopes)
            self._confirm(plan.root, plan, scope)

    def _confirm(self, root: str, approved: TrashUsage | BinEmptyPlan | FinderEmptyPlan, scope: str) -> None:
        usage = approved if isinstance(approved, TrashUsage) else approved.usage
        fields = dict(root=scope, size=format_size(usage.size, self.model.unit), count=format_count(usage.count))
        keys = ("bin_scope_first", "bin_scope_irreversible") if isinstance(approved, BinEmptyPlan) else (
            "bin_first", "bin_irreversible")
        if isinstance(approved, FinderEmptyPlan):
            keys = ("bin_finder_first", "bin_finder_irreversible")
            fields["root"] = tr("bin_finder_scopes", scopes=scope, roots="\n".join(approved.roots))
        title = tr("bin_finder_empty") if isinstance(approved, FinderEmptyPlan) else tr("bin_empty")
        for key in keys:
            answer = ask_bin(self, title, tr(key, **fields),
                             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                             QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                self.refresh()
                return
        self.empty_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.close_box.setEnabled(False)
        self.cards.setEnabled(False)
        self._lock_contents(True)
        self.status.setText(tr("bin_running", root=root))
        worker = EmptyBinWorker(root, approved, self)
        worker.completed.connect(lambda reason: after_threads((worker,), lambda: self._empty_finished(reason), self))
        self._empty_worker = worker
        queue_worker(worker, lambda: not self._closed and self._empty_worker is worker, self, self._not_emptied)

    def _not_emptied(self) -> None:
        """Closed between the second answer and the call: nothing was emptied, and the dialog may go."""
        self._empty_worker = None

    def _empty_finished(self, reason: str) -> None:
        worker = self._empty_worker
        if worker is not None:
            worker.deleteLater()
        self._empty_worker = None
        self.last_error = reason  # kept when closed too: the window shows it before it goes
        if self._closed:
            return
        if worker is not None:
            self.emptied.emit(worker.root)
        self.close_box.setEnabled(True)
        self.cards.setEnabled(True)
        self._lock_contents(False)
        self.refresh()

    def _scan(self, index) -> None:
        if self._empty_worker is None and self._approval_worker is None:
            super()._scan(index)

    def stop(self) -> None:
        """Stop surveys only; an active OS emptying call cannot be canceled."""
        if self._empty_worker is None:
            if self._approval_worker is not None:
                self._approval_worker.cancel.set()
                retire_worker(self._approval_worker, self)
                self._approval_worker = None
                self.cards.setEnabled(True)
                self._lock_contents(False)
            super().stop()
            self.empty_button.setEnabled(False)

    def done(self, result: int) -> None:
        """Wait for an active native emptying or restoring operation before permitting close."""
        if self._empty_worker is None and not (self.putting_back and self.contents.put_back.restoring):
            super().done(result)

    def shutdown(self, *, wait: bool = True) -> None:
        """Join any native operation, the contents listing and the current metadata survey before destruction."""
        if self.contents is not None:
            self.contents.shutdown(wait=wait)
        if wait and self._empty_worker is not None:
            wait_for(self._empty_worker)
            self.last_error, self._empty_worker = self._empty_worker.reason, None
        if self._approval_worker is not None:
            self._approval_worker.cancel.set()
            if wait:
                wait_for(self._approval_worker)
        super().shutdown(wait=wait)
