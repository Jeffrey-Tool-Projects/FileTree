"""*File → Open CSV file list…* (Shift+F3): show an exported file list as read-only results, as WizTree does.

The file is read (``core.csv_import``) and analysed on a ``CsvWorker``, never on the GUI thread; a
million-row file takes a few seconds. The results are a combined-style tree without snapshots, so the
window offers no move or removal for them and every file operation refuses them; *Rescan* and *Rescan
this folder* do nothing for an imported list (``IMPORTED_READER``).
"""

from __future__ import annotations

import os
import threading
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox

from je_file_tree.core.csv_import import import_csv
from je_file_tree.core.formatting import format_count
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import analyse, wait_for

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow


class CsvWorker(QThread):
    """Read and analyse one file list: ``done(ScanOutcome)`` or ``failed(reason)``; nothing when cancelled."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, file: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.file, self.cancel = file, threading.Event()

    def run(self) -> None:
        """Thread body."""
        try:
            outcome = analyse(import_csv(self.file, cancel=self.cancel))
        except InterruptedError:
            return
        except (OSError, ValueError) as error:
            if not self.cancel.is_set():
                self.failed.emit(getattr(error, "strerror", None) or str(error))
            return
        if not self.cancel.is_set():
            self.done.emit(outcome)


class CsvOpener(QObject):
    """The window's one file-list reader at a time."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.worker: CsvWorker | None = None
        self._running: set[CsvWorker] = set()

    @property
    def busy(self) -> bool:
        """Whether a file list is being read."""
        return self.worker is not None

    def choose(self) -> None:
        """Ask for a CSV or TSV file and open it."""
        window = self.window
        if window.scan_running or window.operation_busy or self.busy:
            return
        start = str(window.settings.value("export_dir", os.path.expanduser("~")))
        file, _ = QFileDialog.getOpenFileName(window, tr("action_open_csv"), start, tr("csv_list_filter"))
        if file:
            self.open(file)

    def open(self, file: str) -> None:
        """Read ``file`` on a worker and show it when it is done."""
        if self.window.scan_running or self.window.operation_busy or self.busy:
            return
        worker = CsvWorker(file, self)
        self.worker = worker
        self._running.add(worker)
        worker.done.connect(lambda outcome: self._done(worker, outcome))
        worker.failed.connect(lambda reason: self._failed(worker, reason))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()
        self.window.statusBar().showMessage(tr("csv_reading", file=os.path.basename(file)))

    def stop(self, *, wait: bool = False) -> None:
        """Cancel the reading; with ``wait``, until its thread has ended."""
        if self.worker is not None:
            self.worker.cancel.set()
            self.worker = None
        if wait:
            for worker in list(self._running):
                worker.cancel.set()
                wait_for(worker)

    def _done(self, worker: CsvWorker, outcome: object) -> None:
        if worker is not self.worker:
            return
        self.worker = None
        if self.window.scan_running or self.window.operation_busy or self.window._closing:
            # Started while the list was read: that work owns the results now (code review, U-20261219-06).
            self.window.statusBar().showMessage(tr("csv_dropped", file=os.path.basename(worker.file)))
            return
        root = self.window.show_imported(outcome)
        self.window.statusBar().showMessage(tr("csv_opened", file=os.path.basename(worker.file),
                                               count=format_count(root.file_count)))

    def _failed(self, worker: CsvWorker, reason: str) -> None:
        if worker is not self.worker:
            return
        self.worker = None
        self.window.statusBar().clearMessage()
        QMessageBox.warning(self.window, tr("action_open_csv"), tr("csv_failed", file=worker.file, reason=reason))

    def _finished(self, worker: CsvWorker) -> None:
        self._running.discard(worker)
        if worker is self.worker:
            self.worker = None
        worker.deleteLater()
