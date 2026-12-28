"""The Changes tab: how each folder changed since a saved scan (Export → Folder tree (JSON))."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import ceil

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent, QStaticText, QTextOption, QTransform
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton, QTableView, QToolButton, QVBoxLayout, QWidget,
)

from je_file_tree.core.change_report import ChangeFilter
from je_file_tree.core.compare import FolderChange, SavedScan
from je_file_tree.core.export import ReportInput
from je_file_tree.core.formatting import format_change, format_count, format_size, format_time
from je_file_tree.core.node import Node
from je_file_tree.gui.cards import CardSwitch, TILE_GAP, TILES, tile_size
from je_file_tree.gui.change_filters import ChangeFilterDialog
from je_file_tree.gui.delegates import PathTailDelegate
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import CompareWorker, wait_for
from je_file_tree.gui.tables import ChangesModel, display_path
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller

_FILTER_BATCH = 4096


def configure_change_columns(table: QTableView) -> None:
    """Give the folder path the remaining width and keep its nearest folders visible."""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setMinimumSectionSize(text_scaled(55))
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    table.setTabKeyNavigation(False)
    table.setWordWrap(False)
    table.setItemDelegateForColumn(0, PathTailDelegate(table))
    width = max(text_scaled(88), table.fontMetrics().horizontalAdvance("−1,023.9 MB") + text_scaled(8))
    for column in (1, 2, 3):
        table.setColumnWidth(column, width)


@dataclass(slots=True)
class _Filtering:
    filters: ChangeFilter
    changes: list[FolderChange]
    saved: SavedScan | None = None
    incomplete: bool = False
    position: int = 0
    matches: list[FolderChange] = field(default_factory=list)

    def advance(self) -> bool:
        """Bound input visits per event even when nothing matches."""
        batch = self.changes[self.position:self.position + _FILTER_BATCH]
        self.matches.extend(self.filters.matching(batch))
        self.position += len(batch)
        return self.position == len(self.changes)


class _WrappedSummary(QLabel):
    """The scrolling page needs the height of every displayed line at the actual width."""

    def _wrapped(self, width: int) -> QStaticText:
        text = QStaticText(self.text())
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setTextWidth(max(1, width))
        options = QTextOption()
        options.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        text.setTextOption(options)
        text.prepare(QTransform(), self.font())
        return text

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt
        """Reserve wrapped lines even for paths with no spaces."""
        return ceil(self._wrapped(width).size().height())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt
        """Use the same line breaks for drawing and measurement."""
        text = self._wrapped(self.width())
        with QPainter(self) as painter:
            painter.setPen(self.palette().color(self.foregroundRole()))
            painter.drawStaticText(0, round((self.height() - text.size().height()) / 2), text)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt
        return QSize(1, self.heightForWidth(self.width()))

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()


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
        configure_change_columns(table)
        self.model = model
        self.summary = _WrappedSummary()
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
        self._current: CompareWorker | _Filtering | None = None
        self._running: set[CompareWorker] = set()
        self._wanted: dict[str, object] | None = None  # what was opened and has not been compared yet
        self._changes: list[FolderChange] = []
        self._filters = ChangeFilter()
        self._dialog: ChangeFilterDialog | None = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._filter_next)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.summary, 1)
        bar.addWidget(self.stop_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self.progress)
        self.cards = CardSwitch(table, "changes", corner=self._filter_bar(), empty_text=self._empty_text)
        self.cards.mode_changed.connect(self._fit_list)
        text_size_controller().changed.connect(self._fit_list)
        self.empty_hint = EmptyHint(table, self._empty_text)
        layout.addWidget(self.cards, 1)
        layout.addStretch()
        self.retranslate()

    def _tile_height(self) -> int:
        return tile_size().height() + text_scaled(TILE_GAP) + 2 * self.table.frameWidth()

    def minimum_viewport_height(self) -> int:
        """Keep a whole tile in reach, even if the analysis pane scrolls horizontally."""
        return self._tile_height() + self.table.horizontalScrollBar().sizeHint().height()

    def _fit_list(self) -> None:
        table = self.table
        self.cards.sort.column.setMinimumWidth(text_scaled(62))
        if self.cards.mode == TILES:
            height = self._tile_height()
        else:
            height = (table.horizontalHeader().sizeHint().height() + table.verticalHeader().defaultSectionSize()
                      + table.horizontalScrollBar().sizeHint().height() + 2 * table.frameWidth())
        bar = self.filter_button.sizeHint().height() + self.cards.layout().spacing()
        self.cards.setMinimumHeight(bar + height)

    @property
    def saved(self) -> SavedScan | None:
        """The saved scan compared with, or None."""
        return self._saved

    def report_inputs(self) -> tuple[ReportInput | str, ...]:
        """Snapshot the displayed and pending comparisons for an export without touching the filesystem."""
        wanted = self._wanted or {}
        sources = tuple(scan.source for scan in (self._saved, wanted.get("saved"))
                        if isinstance(scan, SavedScan) and scan.source is not None)
        source = self._current.source if isinstance(self._current, CompareWorker) else None
        if source is not None:
            return (*sources, source)
        opening = wanted.get("file")
        return (*sources, opening) if isinstance(opening, str) else sources

    @property
    def busy(self) -> bool:
        """Whether a comparison or list filter is preparing new rows."""
        return self._current is not None

    @property
    def changes(self) -> list[FolderChange]:
        """All confirmed changes, including rows hidden by the list filter."""
        return self._changes

    def _filter_bar(self) -> QWidget:
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        self.filter_button = QPushButton()
        self.filter_button.clicked.connect(self._edit_filters)
        self.match_count = QLabel()
        self.clear_button = QToolButton()
        self.clear_button.setText("×")
        self.clear_button.clicked.connect(lambda: self._display(_Filtering(ChangeFilter(), self._changes)))
        layout.addWidget(self.filter_button)
        layout.addWidget(self.match_count)
        layout.addWidget(self.clear_button)
        layout.addStretch(1)
        return bar

    def _empty_text(self) -> str:
        return tr("changes_filter_empty") if self._filters != ChangeFilter() else ""

    def _edit_filters(self) -> None:
        if self._dialog is None:
            self._dialog = ChangeFilterDialog(self._filters, self)
            self._dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._dialog.finished.connect(self._edited)
            self._dialog.open()

    def _edited(self, result: int) -> None:
        dialog, self._dialog = self._dialog, None
        if result == QDialog.DialogCode.Accepted and dialog is not None:
            filters = dialog.filters()
            if filters != self._filters:
                self._display(_Filtering(filters, self._changes))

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
        self._filters = ChangeFilter()
        self.incomplete = False
        self._changes = []
        self.model.set_rows([])
        self._update_summary()
        self.shown.emit(False)

    def stop(self, *, wait: bool = False) -> None:
        """Cancel all comparisons. Optionally wait until their threads have ended."""
        if self._dialog is not None:
            self._dialog.reject()
        if self.busy:
            self._set_current(None)
        for worker in self._running.copy():
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def retranslate(self) -> None:
        """Re-read every translated text (and the sizes, after a change of unit)."""
        self.stop_button.setText(tr("changes_stop"))
        self.filter_button.setText(tr("changes_filter"))
        self.filter_button.setAccessibleName(tr("changes_filter"))
        self.clear_button.setToolTip(tr("saved_reset"))
        self.clear_button.setAccessibleName(tr("saved_reset"))
        self.empty_hint.refresh()
        self.cards.refresh_hint()
        self._fit_list()
        self.model.refresh()
        self._update_summary()

    def _run(self, worker: CompareWorker) -> None:
        if self._dialog is not None:
            self._dialog.reject()
        if isinstance(self._current, CompareWorker):
            self._current.cancel.set()
        worker.done.connect(lambda saved, changes: self._done(worker, saved, changes))
        worker.failed.connect(lambda reason: worker is self._current and self._failed(reason))
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._running.add(worker)
        self._set_current(worker)
        worker.start()

    def _set_current(self, work: CompareWorker | _Filtering | None) -> None:
        was_busy = self.busy
        self._current = work
        if isinstance(work, _Filtering):
            self._timer.start(0)
        else:
            self._timer.stop()
        self._update_summary()
        if self.busy != was_busy:
            self.busy_changed.emit(self.busy)

    def _done(self, worker: CompareWorker, saved: SavedScan, changes: list[FolderChange]) -> None:
        if worker is not self._current:
            return
        self._wanted = {"saved": saved}
        self._display(_Filtering(self._filters, changes, saved, worker.incomplete))

    def _display(self, work: _Filtering) -> None:
        if work.filters == ChangeFilter():
            self._publish(work, work.changes)
        elif work.advance():
            self._publish(work, work.matches)
        else:
            self._set_current(work)

    def _filter_next(self) -> None:
        work = self._current
        if isinstance(work, _Filtering) and work.advance():
            self._publish(work, work.matches)

    def _publish(self, work: _Filtering, rows: list[FolderChange]) -> None:
        selected = self.table.selectionModel().selectedRows()
        keep = self.model.row_at(selected[0].row()) if selected and work.saved is None else None
        if work.saved is not None:
            self._wanted = None
            self._saved = work.saved
            self.incomplete = work.incomplete
            self._changes = work.changes
        self._filters = work.filters
        self.model.set_rows(rows)
        restored = None
        if keep is not None:
            for index in range(self.model.rowCount()):
                if self.model.row_at(index) is keep:
                    restored = self.table.model().index(index, 0)
                    self.table.setCurrentIndex(restored)
                    break
        self._set_current(None)
        if restored is not None:
            self.cards.active.scrollTo(restored)
        if work.saved is not None:
            self.shown.emit(True)

    def _failed(self, reason: str) -> None:
        self._wanted = None
        self._set_current(None)
        self.failed.emit(reason)

    def _update_summary(self) -> None:
        self.summary.setText(self._summary_text())
        filtered = self._filters != ChangeFilter()
        self.match_count.setText(tr("changes_filter_count", shown=format_count(self.model.rowCount()),
                                    count=format_count(len(self._changes))))
        self.match_count.setVisible(filtered)
        self.clear_button.setVisible(filtered)
        self.filter_button.setEnabled(self._saved is not None)
        self.progress.setAccessibleName(tr("changes_filtering" if isinstance(self._current, _Filtering)
                                           else "changes_running"))
        self.progress.setVisible(self.busy)
        self.cards.setVisible(not self.busy)

    def _summary_text(self) -> str:
        if isinstance(self._current, _Filtering):
            return tr("changes_filtering")
        if self._current is not None:
            return tr("changes_running")
        saved, root = self._saved, self._root
        if root is None and self._wanted is not None:
            return tr("changes_waiting")
        if saved is None or root is None:
            return ""
        path = display_path(saved.root or tr("multi_roots"))
        when = saved_time(saved.saved)
        count = format_count(len(self._changes))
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
