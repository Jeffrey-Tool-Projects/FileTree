"""The Changes tab: how each folder changed since a saved scan (Export → Folder tree (JSON))."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QTableView, QVBoxLayout, QWidget

from je_file_tree.core.compare import FolderChange, SavedScan
from je_file_tree.core.export import ReportInput
from je_file_tree.core.formatting import format_change, format_count, format_size, format_time
from je_file_tree.core.node import Node
from je_file_tree.gui.cards import CardSwitch
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import CompareWorker, wait_for
from je_file_tree.gui.tables import ChangesModel


class ChangesPanel(QWidget):
    """A summary line, a *Stop comparing* button and the changed folders, the biggest growth first.

    Reading the saved scan and comparing run on a ``CompareWorker`` (half a second each on 86,000
    folders); only the latest comparison is shown. ``shown(bool)`` tells whether there is a comparison
    to show, ``failed(str)`` that a file was not a saved scan.
    """

    shown = Signal(bool)
    busy_changed = Signal(bool)
    failed = Signal(str)

    def __init__(self, table: QTableView, model: ChangesModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.table = table
        self.model = model
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(6)
        self.stop_button = QPushButton()
        self.stop_button.clicked.connect(self.stop_comparing)
        self._root: Node | None = None
        self._saved: SavedScan | None = None
        self._stopped = False
        self.incomplete = False
        self._current: CompareWorker | None = None
        self._running: set[CompareWorker] = set()
        self._wanted: dict[str, object] | None = None  # what was opened and has not been compared yet
        self._changes: list[FolderChange] = []
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.summary, 1)
        bar.addWidget(self.stop_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self.progress)
        self.cards = CardSwitch(table, "changes")
        layout.addWidget(self.cards, 1)
        layout.addStretch()
        self.retranslate()

    @property
    def saved(self) -> SavedScan | None:
        """The saved scan compared with, or None."""
        return self._saved

    def report_inputs(self) -> tuple[ReportInput | str, ...]:
        """Snapshot the displayed and pending comparisons for an export without touching the filesystem."""
        wanted = self._wanted or {}
        sources = tuple(scan.source for scan in (self._saved, wanted.get("saved"))
                        if isinstance(scan, SavedScan) and scan.source is not None)
        source = self._current.source if self._current is not None else None
        if source is not None:
            return (*sources, source)
        opening = wanted.get("file")
        return (*sources, opening) if isinstance(opening, str) else sources

    @property
    def busy(self) -> bool:
        """Whether a comparison is running whose result will be shown."""
        return self._current is not None

    @property
    def changes(self) -> list[FolderChange]:
        """The changes on screen."""
        return self._changes

    def open(self, file: str) -> None:
        """Read the saved scan ``file`` and compare the tree with it (``failed`` when it is not one)."""
        self._wanted = {"file": file}
        self.refresh()

    def compare_saved(self, saved: SavedScan) -> None:
        """Compare with worker-loaded local history, including deeply nested saved trees."""
        self._wanted = {"saved": saved}
        self.refresh()

    def set_root(self, root: Node | None, *, partial: bool = False) -> None:
        """Compare this tree from now on (None while a scan runs: the list waits for the result)."""
        if self._root is not root:
            self.stop()
            if self._wanted is None and self._saved is not None:
                self._wanted = {"saved": self._saved}
            self._saved = None
            self.incomplete = False
            self._changes = []
            self.model.set_rows([])
        self._root = root
        self._stopped = partial
        if root is None:
            self._update_summary()
            return
        self.refresh()

    def refresh(self) -> None:
        """Compare again after the tree changed: with what was opened last, also when it is still being read."""
        wanted = self._wanted or ({"saved": self._saved} if self._saved is not None else None)
        if self._root is not None and wanted is not None:
            self._run(CompareWorker(self._root, parent=self, interrupted=self._stopped, **wanted))

    def stop_comparing(self) -> None:
        """Forget the saved scan and hide the comparison."""
        self.stop()
        self._saved = self._wanted = None
        self.incomplete = False
        self._changes = []
        self.model.set_rows([])
        self._update_summary()
        self.shown.emit(False)

    def stop(self, *, wait: bool = False) -> None:
        """Cancel all comparisons. Optionally wait until their threads have ended."""
        if self.busy:
            self._set_current(None)
        for worker in self._running.copy():
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def retranslate(self) -> None:
        """Re-read every translated text (and the sizes, after a change of unit)."""
        self.stop_button.setText(tr("changes_stop"))
        self.progress.setAccessibleName(tr("changes_running"))
        self.model.refresh()
        self._update_summary()

    def _run(self, worker: CompareWorker) -> None:
        if self._current is not None:
            self._current.cancel.set()
        worker.done.connect(lambda saved, changes: self._done(worker, saved, changes))
        worker.failed.connect(lambda reason: worker is self._current and self._failed(reason))
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._running.add(worker)
        self._set_current(worker)
        worker.start()

    def _set_current(self, worker: CompareWorker | None) -> None:
        was_busy = self.busy
        self._current = worker
        self._update_summary()
        if self.busy != was_busy:
            self.busy_changed.emit(self.busy)

    def _done(self, worker: CompareWorker, saved: SavedScan, changes: list[FolderChange]) -> None:
        if worker is not self._current:
            return
        self._wanted = None
        self._saved = saved
        self.incomplete = worker.incomplete
        self._changes = changes
        self.model.set_rows(changes)
        self._set_current(None)
        self.shown.emit(True)

    def _failed(self, reason: str) -> None:
        self._wanted = None
        self._set_current(None)
        self.failed.emit(reason)

    def _update_summary(self) -> None:
        self.summary.setText(self._summary_text())
        self.progress.setVisible(self.busy)
        self.cards.setVisible(not self.busy)

    def _summary_text(self) -> str:
        if self._current is not None:
            return tr("changes_running")
        saved, root = self._saved, self._root
        if root is None and self._wanted is not None:
            return tr("changes_waiting")
        if saved is None or root is None:
            return ""
        path = saved.root or tr("multi_roots")
        when = saved_time(saved.saved)
        count = format_count(self.model.rowCount())
        if self.incomplete:
            summary = tr("changes_partial", path=path, when=when, count=count)
        else:
            summary = tr("changes_summary", path=path, when=when, count=count,
                         before=format_size(saved.size, self.model.unit), now=format_size(root.size, self.model.unit),
                         change=format_change(root.size - saved.size, self.model.unit))
        if saved.max_depth is not None:
            summary += " " + tr("changes_depth", depth=str(saved.max_depth))
        return summary


def saved_time(saved: str) -> str:
    """When a scan was saved, in the window's date format."""
    try:
        return format_time(datetime.fromisoformat(saved).timestamp()) or tr("changes_unknown_time")
    except (ValueError, OverflowError, OSError):
        return tr("changes_unknown_time")
