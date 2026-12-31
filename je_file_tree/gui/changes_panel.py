"""The Changes tab: how each folder changed since a saved scan (Export → Folder tree (JSON))."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from html import escape
from math import ceil

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent, QStaticText, QTextOption, QTransform
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton, QTableView,
    QToolButton, QVBoxLayout, QWidget,
)

from je_file_tree.core.change_page import ChangePage, ScanStamp, write_change_page
from je_file_tree.core.change_report import ChangeFilter, collect_changes
from je_file_tree.core.compare import FolderChange, SavedScan, comparison_depth
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.export import ReportInput, ReportTarget
from je_file_tree.core.formatting import format_change, format_count, format_size, format_time
from je_file_tree.core.growth import GrowthCheck
from je_file_tree.core.node import Node
from je_file_tree.core.scan_overview import DEFAULT_ROWS
from je_file_tree.gui.cards import CardSwitch, TILE_GAP, TILES, tile_size
from je_file_tree.gui.change_selection import ChangeSelection, selected_change_paths
from je_file_tree.gui.change_export import ChangePageButton
from je_file_tree.gui.change_filters import ChangeFilterDialog, ChangeView
from je_file_tree.gui.delegates import PathTailDelegate
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.live_growth import LiveTarget
from je_file_tree.gui.saved_growth import GrowthPreview, SavedGrowthDialog
from je_file_tree.gui.scan_worker import ChangeOptions, CompareWorker, wait_for
from je_file_tree.gui.tables import ChangesModel, display_path
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.report_files import change_labels

_FILTER_BATCH = 4096


def configure_change_columns(table: QTableView) -> None:
    """Give the folder path the remaining width and keep its nearest folders visible."""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setMinimumSectionSize(text_scaled(55))
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    table.setTabKeyNavigation(False)
    table.setWordWrap(False)
    table.setItemDelegateForColumn(0, PathTailDelegate(table))
    width = max(text_scaled(88), table.fontMetrics().horizontalAdvance("−1,023.9 MB") + text_scaled(8))
    for column in (1, 2, 3):
        table.setColumnWidth(column, width)


def _locations(root: Node) -> tuple[str, ...]:
    """Use only the scan roots, never their descendants, to identify a rescan."""
    path = root.path
    return (path,) if path is not None else ("", *(child.name for child in root.children))


@dataclass(frozen=True, slots=True)
class _Limits:
    baseline: SavedScan
    locations: tuple[str, ...]
    preview: GrowthPreview


@dataclass(slots=True)
class _Filtering:
    view: ChangeView
    changes: list[FolderChange]
    saved: SavedScan | None = None
    incomplete: bool = False
    live_partial: bool = False
    coverage: Coverage | None = None
    checks: tuple[GrowthCheck, ...] = ()
    position: int = 0
    matches: list[FolderChange] = field(default_factory=list)

    def advance(self) -> bool:
        """Bound input visits per event even when nothing matches."""
        batch = self.changes[self.position:self.position + _FILTER_BATCH]
        self.matches.extend(self.view.filters.matching(batch))
        self.position += len(batch)
        return self.position == len(self.changes)


class _WrappedSummary(QLabel):
    """The scrolling page needs the height of every displayed line at the actual width."""

    _source = ""
    _short = ""

    def describe(self, text: str, path: str, short: str) -> None:
        """Always expose the unabridged summary through the tooltip and accessible label."""
        self._source, self._short = path, short
        self.setText(text)
        self.setToolTip(f"<p>{escape(text)}</p>" if path else "")

    def _wrapped(self, width: int) -> QStaticText:
        full = self._layout_text(self.text(), width)
        metrics = self.fontMetrics()
        if not self._short or full.size().height() <= 3 * metrics.lineSpacing() + 1:
            return full
        tail = metrics.elidedText(self._source, Qt.TextElideMode.ElideLeft, min(width, text_scaled(130)))
        return self._layout_text(tail + " · " + self._short, width)

    def _layout_text(self, content: str, width: int) -> QStaticText:
        text = QStaticText(content)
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


class _FilterBar(QWidget):
    """Wrap the export button before the adjacent sort or view switches leave the viewport."""

    wrapped = Signal()

    def __init__(self, filters: QHBoxLayout, export: ChangePageButton) -> None:
        super().__init__()
        self._filters, self._export = filters, export
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.addLayout(filters, 1)
        self._row.addWidget(export, 0, Qt.AlignmentFlag.AlignRight)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Allow the scroll area to shrink past the width of a single line."""
        width = max(self._filters.minimumSize().width(), self._export.minimumSizeHint().width())
        return QSize(width, super().minimumSizeHint().height())

    def event(self, event: QEvent) -> bool:
        """Re-evaluate when the localized labels, counts or available width change."""
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            width = self._filters.minimumSize().width() + self._row.spacing() + self._export.minimumSizeHint().width()
            directions = QHBoxLayout.Direction
            target = directions.TopToBottom if width > self.width() else directions.LeftToRight
            if target != self._row.direction():
                self._row.setDirection(target)
                self.wrapped.emit()
        return super().event(event)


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
        self.limits_button = QPushButton()
        self.limits_button.clicked.connect(self._edit_limits)
        self._root: Node | None = None
        self._saved: SavedScan | None = None
        self._stopped = False
        self.incomplete = False
        self._live_partial = False
        self._coverage: Coverage | None = None
        self._limits: _Limits | None = None
        self._growth_dialog: SavedGrowthDialog | None = None
        self._current: CompareWorker | _Filtering | None = None
        self._running: set[CompareWorker] = set()
        self._wanted: dict[str, object] | None = None  # what was opened and has not been compared yet
        self._changes: list[FolderChange] = []
        self._view = ChangeView()
        self._dialog: ChangeFilterDialog | None = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._filter_next)
        self._build_layout()
        self.retranslate()

    def _build_layout(self) -> None:
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.summary, 1)
        self._commands = QHBoxLayout()
        self._commands.addWidget(self.limits_button)
        self._commands.addWidget(self.stop_button)
        bar.addLayout(self._commands)
        bar.setAlignment(self._commands, Qt.AlignmentFlag.AlignVCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self.progress)
        self._toolbar = self._filter_bar()
        self.cards = CardSwitch(self.table, "changes", corner=self._toolbar, empty_text=self._empty_text)
        self._toolbar.wrapped.connect(self._fit_list)
        self.cards.mode_changed.connect(self._fit_list)
        text_size_controller().changed.connect(self._fit_list)
        self.empty_hint = EmptyHint(self.table, self._empty_text)
        layout.addWidget(self.cards, 1)
        layout.addStretch()

    def _tile_height(self) -> int:
        return tile_size().height() + text_scaled(TILE_GAP) + 2 * self.table.frameWidth()

    def minimum_viewport_height(self) -> int:
        """Keep a whole tile in reach, even if the analysis pane scrolls horizontally."""
        return self._tile_height() + self.table.horizontalScrollBar().sizeHint().height()

    def _fit_list(self) -> None:
        self._fit_commands()
        table = self.table
        self.cards.sort.column.setMinimumWidth(text_scaled(62))
        if self.cards.mode == TILES:
            height = self._tile_height()
        else:
            height = (table.horizontalHeader().sizeHint().height() + table.verticalHeader().defaultSectionSize()
                      + table.horizontalScrollBar().sizeHint().height() + 2 * table.frameWidth())
        bar = self._toolbar.minimumSizeHint().height() + self.cards.layout().spacing()
        self.cards.setMinimumHeight(bar + height)

    def _fit_commands(self) -> None:
        width = self.limits_button.sizeHint().width() + self.stop_button.sizeHint().width()
        vertical = self.width() < width + text_scaled(318)
        direction = QHBoxLayout.Direction
        self._commands.setDirection(direction.TopToBottom if vertical else direction.LeftToRight)
        self.html.setText("HTML…" if self.width() < text_scaled(390) else tr("delta_page_short"))

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt
        """Keep room for the comparison and its first visible row at large text sizes."""
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_commands()

    @property
    def saved(self) -> SavedScan | None:
        """The saved scan compared with, or None."""
        return self._saved

    def report_inputs(self) -> tuple[ReportInput | str, ...]:
        """Snapshot the displayed and pending comparisons for an export without touching the filesystem."""
        wanted = self._wanted or {}
        sources = tuple(scan.source for scan in (self._saved, wanted.get("saved"))
                        if isinstance(scan, SavedScan) and scan.source is not None)
        if self._limits:
            sources += self._limits.preview.inputs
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

    @property
    def depth(self) -> int | None:
        """The last published comparison's depth, including any shallower recorded limit."""
        return comparison_depth(self._saved, max_depth=self._view.depth) if self._saved is not None else None

    @property
    def breakdown(self) -> bool:
        """Whether the current change rows count each byte only once."""
        return self._view.breakdown

    def html_writer(self, *, shared: bool = False) -> Callable[[str | ReportTarget], int] | None:
        """Freeze the displayed comparison before opening a file dialog. Rank the rows off the GUI thread."""
        if self.busy or self._saved is None or self._root is None:
            return None
        before = ScanStamp.snapshot(self._saved)
        later = ScanStamp(self._root.path, None, None if self._live_partial else self._root.size)
        changes, view, depth, language = self._changes, self._view, self.depth, current_language()
        limits = self._limits.preview.checks if self._limits else ()

        def write(target: str | ReportTarget) -> int:
            report = collect_changes(changes, limit=DEFAULT_ROWS, filters=view.filters)
            page = ChangePage(before, later, report, view.filters, depth, view.breakdown, limits)
            write_change_page(page, target, change_labels(language), shared=shared)
            return len(report.rows)

        return write

    def _filter_bar(self) -> _FilterBar:
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.filter_button = QPushButton()
        self.filter_button.clicked.connect(self._edit_filters)
        self.match_count = QLabel()
        self.clear_button = QToolButton()
        self.clear_button.setText("×")
        self.clear_button.clicked.connect(lambda: self._apply(ChangeView()))
        self.html = ChangePageButton(tr("delta_live_preview", count=format_count(DEFAULT_ROWS)))
        layout.addWidget(self.filter_button)
        layout.addWidget(self.match_count)
        layout.addWidget(self.clear_button)
        layout.addStretch(1)
        return _FilterBar(layout, self.html)

    def _empty_text(self) -> str:
        return tr("changes_filter_empty") if self._view != ChangeView() else ""

    def _edit_filters(self) -> None:
        if self._dialog is None and self._growth_dialog is None and not self.busy and self._saved is not None:
            self._dialog = ChangeFilterDialog(self._view, self)
            self._dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._dialog.finished.connect(self._edited)
            self._dialog.open()

    def _edit_limits(self) -> None:
        if (self._growth_dialog is not None or self._dialog is not None or self.busy
                or self._saved is None or self._root is None or self._coverage is None):
            return
        target = LiveTarget(self._root, self._coverage, self._stopped)
        preview = self._limits.preview if self._limits else GrowthPreview()
        paths = selected_change_paths(self.table, self.model) if self._saved.root is not None else ()
        dialog = SavedGrowthDialog(self._saved, target, preview, self, selected=paths,
                                   sources=self.report_inputs())
        self._growth_dialog = dialog
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(self._limits_edited)
        dialog.open()

    def _limits_edited(self, result: int) -> None:
        dialog, self._growth_dialog = self._growth_dialog, None
        if (result == QDialog.DialogCode.Accepted and dialog is not None and dialog.apply.isEnabled()
                and self._saved is not None and self._root is not None and not self.busy):
            preview = dialog.preview
            self._limits = _Limits(self._saved, _locations(self._root), preview) if preview.rules else None
            self._update_summary()

    def _close_limits(self, *, wait: bool = False) -> None:
        dialog = self._growth_dialog
        if dialog is not None:
            # A deferred close may still carry Accepted from the previous comparison.
            dialog.apply.setEnabled(False)
            dialog.shutdown(wait=wait)
            dialog.reject()

    def _edited(self, result: int) -> None:
        dialog, self._dialog = self._dialog, None
        if result == QDialog.DialogCode.Accepted and dialog is not None:
            self._apply(dialog.settings())

    def _apply(self, view: ChangeView) -> None:
        if self.busy or self._saved is None or self._root is None or view == self._view:
            return
        if (view.depth, view.breakdown) == (self._view.depth, self._view.breakdown):
            self._display(_Filtering(view, self._changes))
        else:
            self._compare(view, saved=self._saved)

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
            self._coverage = None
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
            self._compare(self._view, **wanted)

    def stop_comparing(self) -> None:
        """Forget the saved scan and hide the comparison."""
        self.stop()
        self._saved = self._wanted = None
        self._limits = self._coverage = None
        self._view = ChangeView()
        self.incomplete = False
        self._changes = []
        self.model.set_rows([])
        self._update_summary()
        self.shown.emit(False)

    def stop(self, *, wait: bool = False) -> None:
        """Cancel all comparisons. Optionally wait until their threads have ended."""
        self._close_limits(wait=wait)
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
        self.limits_button.setText(tr("saved_limits"))
        self.limits_button.setToolTip(tr("live_limit_note"))
        self.limits_button.setAccessibleDescription(tr("live_limit_note"))
        self.filter_button.setText(tr("changes_filter"))
        self.filter_button.setAccessibleName(tr("changes_filter"))
        self.html.retranslate(tr("delta_live_preview", count=format_count(DEFAULT_ROWS)))
        self.clear_button.setToolTip(tr("saved_reset"))
        self.clear_button.setAccessibleName(tr("saved_reset"))
        self.empty_hint.refresh()
        self.cards.refresh_hint()
        self._fit_list()
        self.model.refresh()
        self._update_summary()

    def _compare(self, view: ChangeView, *, saved: SavedScan | None = None, file: str | None = None) -> None:
        if self._root is None:
            return
        self._close_limits()
        limits = self._limits
        reuse = limits is not None and limits.baseline is saved and limits.locations == _locations(self._root)
        scope = ChangeOptions(view.depth, view.breakdown, limits.preview.rules if reuse else ())
        worker = CompareWorker(self._root, saved=saved, file=file, parent=self, interrupted=self._stopped,
                               scope=scope)
        if self._dialog is not None:
            self._dialog.reject()
        if isinstance(self._current, CompareWorker):
            self._current.cancel.set()
        worker.done.connect(lambda scan, changes: self._done(worker, view, scan, changes))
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

    def _done(self, worker: CompareWorker, view: ChangeView, saved: SavedScan, changes: list[FolderChange]) -> None:
        if worker is not self._current:
            return
        self._wanted = {"saved": saved}
        self._display(_Filtering(view, changes, saved, worker.incomplete, worker.live_partial,
                                 worker.coverage, worker.checks))

    def _display(self, work: _Filtering) -> None:
        if work.view.filters == ChangeFilter():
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
        keep = ChangeSelection.capture(self.table, self.model) if work.saved is None else ChangeSelection()
        if work.saved is not None:
            self._wanted = None
            self._saved = work.saved
            self.incomplete = work.incomplete
            self._live_partial = work.live_partial
            self._coverage = work.coverage
            if self._limits and work.checks:
                updated = replace(self._limits.preview, checks=work.checks)
                self._limits = _Limits(work.saved, self._limits.locations, updated)
            else:
                self._limits = None
            self._changes = work.changes
        self._view = work.view
        self.model.set_rows(rows)
        restored = keep.restore(self.table, self.model)
        self._set_current(None)
        if restored is not None:
            self.cards.active.scrollTo(restored)
        if work.saved is not None:
            self.shown.emit(True)

    def _failed(self, reason: str) -> None:
        self._wanted = None
        if self._saved is None:
            self._limits = None  # no longer retaining the baseline for a rescan
        self._set_current(None)
        self.failed.emit(reason)

    def _update_summary(self) -> None:
        ready = self._saved is not None and self._root is not None and not self.busy
        path = display_path(self._saved.root or tr("multi_roots")) if ready else ""
        short = self._summary_text(compact=True) if ready and self._limits and not self.incomplete else ""
        self.summary.describe(self._summary_text(), path, short)
        filtered = self._view != ChangeView()
        self.match_count.setText(tr("changes_filter_count", shown=format_count(self.model.rowCount()),
                                    count=format_count(len(self._changes))))
        self.match_count.setVisible(filtered)
        self.clear_button.setVisible(filtered)
        self.clear_button.setEnabled(not self.busy)
        self.filter_button.setEnabled(self._saved is not None and not self.busy)
        self.limits_button.setEnabled(self.filter_button.isEnabled() and self._coverage is not None)
        self.html.setEnabled(self.filter_button.isEnabled())
        self.progress.setAccessibleName(tr("changes_filtering" if isinstance(self._current, _Filtering)
                                           else "changes_running"))
        self.progress.setVisible(self.busy)
        self.cards.setVisible(not self.busy)

    def _summary_text(self, *, compact: bool = False) -> str:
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
            summary = tr("changes_compact" if compact else "changes_summary", path=path, when=when, count=count,
                         before=format_size(saved.size, self.model.unit), now=format_size(root.size, self.model.unit),
                         change=format_change(root.size - saved.size, self.model.unit))
        if self.depth is not None:
            summary += " " + (f"{tr('saved_depth')} {self.depth}" if compact else
                              tr("changes_depth", depth=str(self.depth)))
        if self.breakdown:
            summary += " " + tr("saved_breakdown" if compact else "saved_breakdown_hint")
        if self._limits:
            summary += "   " + self._limits.preview.summary()
        return summary


def saved_time(saved: str) -> str:
    """When a scan was saved, in the window's date format."""
    try:
        return format_time(datetime.fromisoformat(saved).timestamp()) or tr("changes_unknown_time")
    except (ValueError, OverflowError, OSError):
        return tr("changes_unknown_time")
