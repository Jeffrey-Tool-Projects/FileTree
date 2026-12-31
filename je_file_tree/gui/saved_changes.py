"""Read-only changes between two saved scans, in a standalone window or from Compare computers."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass, replace
from html import escape
from typing import Literal

from PySide6.QtCore import QSize, QThread, Qt, Slot
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QSizePolicy, QTableView, QTextEdit, QVBoxLayout, QWidget,
)

from je_file_tree.core import export
from je_file_tree.core.change_page import ChangePage, ScanStamp, write_change_page
from je_file_tree.core.change_report import ChangeFilter, ChangeReport, collect_changes
from je_file_tree.core.compare import (
    ComparisonCancelledError, FolderChange, SavedScan, SavedScanError, comparison_depth, iter_saved_changes,
)
from je_file_tree.core.formatting import format_change, format_count, format_size
from je_file_tree.core.growth import GrowthCheck
from je_file_tree.core.scan_overview import DEFAULT_ROWS, ImportedScan
from je_file_tree.gui.change_export import ChangePageButton, choose_change_page
from je_file_tree.gui.change_filters import field_label, filter_fields, scope_fields
from je_file_tree.gui.change_selection import ChangeSelection, selected_change_paths
from je_file_tree.gui.changes_panel import configure_change_columns, saved_time
from je_file_tree.gui.growth_files import LoadedLimits
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.report_output import ReportInputs, ReportSourceError, checked_report, choose_report
from je_file_tree.gui.saved_growth import GrowthPreview, SavedGrowthDialog
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.search_ranges import exact_bytes
from je_file_tree.gui.tables import ChangesModel, Column, display_path
from je_file_tree.gui.text_scale import compact_rows
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog
from je_file_tree.report_files import change_labels

_LOG = logging.getLogger(__name__)
_PageMode = Literal["full", "shared"]


@dataclass(frozen=True, slots=True)
class _Request:
    before: SavedScan
    after: SavedScan
    depth: int | None
    breakdown: bool
    filters: ChangeFilter
    preview: ChangeReport | None = None
    growth: GrowthPreview = GrowthPreview()


class _ComparisonWorker(QThread):
    def __init__(self, request: _Request, target: str | None, sources: ReportInputs, parent: QWidget, *,
                 html: _PageMode | None = None) -> None:
        super().__init__(parent)
        self.request, self.target, self.sources = request, target, sources
        self.html, self.language = html, current_language()
        self.cancel = threading.Event()
        self.report: ChangeReport | None = None
        self.error_key: str | None = None
        self.reason = ""

    def run(self) -> None:
        """Run a preview or full export with one cancellation event throughout."""
        request = self.request
        try:
            target = checked_report(self.target, self.sources) if self.target is not None else None
            preview = request.preview
            if target is not None and self.html:
                if preview is None:
                    return
                page = ChangePage(ScanStamp.snapshot(request.before), ScanStamp.snapshot(request.after),
                                  preview, request.filters, request.depth, request.breakdown, request.growth.checks)
                write_change_page(page, target, change_labels(self.language), cancel=self.cancel,
                                  shared=self.html == "shared")
                self.report = preview
                return
            if target is not None and preview is not None and len(preview.rows) == preview.count:
                # Reusing 1,000 matches from 120,000 folders cut median export time from 284 to 11 ms (7 Windows runs).
                export.export_changes_csv(preview.rows, target, cancel=self.cancel)
                self.report = preview
                return
            rows = iter_saved_changes(request.before, request.after, max_depth=request.depth,
                                      breakdown=request.breakdown, cancel=self.cancel)
            self.report = collect_changes(rows, limit=DEFAULT_ROWS, filters=request.filters,
                                          csv=target, cancel=self.cancel)
        except ComparisonCancelledError:
            return
        except SavedScanError:
            self.error_key = "saved_totals_error"
        except ReportSourceError:
            self.error_key = "report_source_unavailable"
        except export.ReportTargetError:
            self.error_key = "overview_scans_output"
        except Exception as error:  # noqa: BLE001 - report failed previews and exports without retaining their scans
            if not isinstance(error, OSError):
                _LOG.exception("Unexpected saved comparison failure")
            self.reason = str(error) or type(error).__name__
            if self.target is None:
                self.error_key = "compare_error"
            else:
                self.error_key = "export_failed"
                self.reason = f"{self.target}\n{self.reason}"


class _SavedChangesModel(ChangesModel):
    def build_columns(self) -> Sequence[Column[FolderChange]]:
        """Keep the recorded separators and use two historical headings."""
        path, before, after, change = super().build_columns()
        return (replace(path, text=lambda row: display_path(row.path) or tr("changes_whole_scan")), before,
                replace(after, title_key="saved_after"), change)


class ComparisonStatus(QTextEdit):
    """Give long scan paths and error details two lines, with the rest available by scrolling."""

    def __init__(self) -> None:
        super().__init__()
        self.setAccessibleName(tr("comparison_status"))
        self.setReadOnly(True)
        self.setAcceptDrops(False)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.document().setDocumentMargin(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Follow the current text size even when the window is already open."""
        return QSize(1, 2 * self.fontMetrics().lineSpacing() + 6)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Keep room for the result table."""
        return self.minimumSizeHint()

    def setText(self, text: str) -> None:  # noqa: N802 - Qt
        """Show file names literally and start each message at the top."""
        self.setPlainText(text)
        self.verticalScrollBar().setValue(0)

    def text(self) -> str:
        """Return the complete message, including lines outside the viewport."""
        return self.toPlainText()


def _message() -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class SavedChangesDialog(WorkerDialog):
    """Compare and export changes for one pair without reopening any source."""

    def __init__(self, scans: Sequence[ImportedScan], unit: str, parent: QWidget | None = None,
                 *, initial: LoadedLimits | None = None) -> None:
        super().__init__(parent)
        self._scans = tuple(scans)
        self._sources = tuple(item.source for item in scans if item.source is not None)
        self._closed = False
        self._current: _ComparisonWorker | None = None
        self._request: _Request | None = None
        self._selection = ChangeSelection()
        self._scope: tuple[int, int, int, bool] | None = None
        self._limits: dict[tuple[int, int], GrowthPreview] = {}
        if initial is not None:
            # A named startup input remains protected after the user clears every rule.
            self._sources += (initial.source,)
            preview = GrowthPreview(initial.text, initial.result.checks, initial.result.rules, (initial.source,))
            self._remember_limits(0, 1, preview, initial.result.reverse)
        self.setWindowTitle(tr("saved_changes").removesuffix("…"))
        fit_window(self, 980, 640)
        self.model = _SavedChangesModel(self)
        self.model.unit = unit
        self.table = self._make_table()
        self.summary, self.status = _message(), ComparisonStatus()
        self.before, self.after = self._selector(0), self._selector(1)
        self.swap = QPushButton(tr("saved_swap"))
        self.swap.clicked.connect(self._swap)
        self.path, self.kind, self.minimum, self.units = filter_fields(ChangeFilter())
        self.depth, self.breakdown = scope_fields()
        self.limits = QPushButton(tr("saved_limits"))
        self.limits.setAccessibleDescription(tr("saved_limit_note"))
        self.limits.setToolTip(tr("delta_budget_note"))
        self.limits.clicked.connect(self._edit_limits)
        self.apply, self.reset = QPushButton(tr("saved_apply")), QPushButton(tr("saved_reset"))
        self.apply.setDefault(True)
        self.apply.clicked.connect(self._apply)
        self.reset.clicked.connect(self._reset)
        self.csv, self.stop = QPushButton(tr("saved_csv")), QPushButton(tr("action_stop"))
        self.html = ChangePageButton(tr("delta_preview"))
        self.csv.clicked.connect(self._export)
        self.html.requested.connect(self._export_page)
        self.stop.clicked.connect(self._stop)
        for button in (self.swap, self.limits, self.reset, self.csv, self.stop):
            button.setAutoDefault(False)
        self._controls = QWidget()
        self._assemble()
        for combo in (self.before, self.after, self.kind, self.units):
            combo.currentIndexChanged.connect(self._changed)
        self.depth.valueChanged.connect(self._changed)
        self.path.textChanged.connect(self._changed)
        self.minimum.textChanged.connect(self._changed)
        self.breakdown.toggled.connect(self._changed)
        self._changed()
        self._apply()

    def _selector(self, index: int) -> QComboBox:
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for entry in self._scans:
            size = tr("history_incomplete") if entry.scan.partial else format_size(entry.scan.size, self.model.unit)
            text = tr("overview_scans_item", label=display_path(entry.label), size=size,
                      saved=saved_time(entry.scan.saved))
            combo.addItem(text)
            combo.setItemData(combo.count() - 1, f"<p>{escape(text)}</p>", Qt.ItemDataRole.ToolTipRole)
        combo.setCurrentIndex(index)
        return combo

    def _make_table(self) -> QTableView:
        table = QTableView()
        table.setAccessibleName(self.windowTitle())
        table.setModel(self.model)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().hide()
        compact_rows(table)
        header = table.horizontalHeader()
        header.setSortIndicatorClearable(True)
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        table.setSortingEnabled(True)
        configure_change_columns(table)
        install_copy(table)
        return table

    def _assemble(self) -> None:
        grid = QGridLayout(self._controls)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(4, 1)
        pair = QHBoxLayout()
        pair.addWidget(field_label("column_before", self.before))
        pair.addWidget(self.before, 1)
        pair.addWidget(self.swap)
        pair.addWidget(field_label("saved_after", self.after))
        pair.addWidget(self.after, 1)
        grid.addLayout(pair, 0, 0, 1, 5)
        grid.addWidget(field_label("saved_path", self.path), 1, 0)
        grid.addWidget(self.path, 1, 1, 1, 2)
        grid.addWidget(field_label("saved_kind", self.kind), 1, 3)
        grid.addWidget(self.kind, 1, 4)
        grid.addWidget(field_label("saved_minimum", self.minimum), 2, 0)
        grid.addWidget(self.minimum, 2, 1)
        grid.addWidget(self.units, 2, 2)
        grid.addWidget(field_label("saved_depth", self.depth), 2, 3)
        grid.addWidget(self.depth, 2, 4)
        actions = QHBoxLayout()
        actions.addWidget(self.breakdown)
        actions.addStretch()
        actions.addWidget(self.limits)
        actions.addWidget(self.reset)
        actions.addWidget(self.apply)
        grid.addLayout(actions, 3, 0, 1, 5)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.csv)
        bottom.addWidget(self.html)
        bottom.addWidget(self.stop)
        bottom.addWidget(close, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(self._controls)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.status)
        layout.addLayout(bottom)
        QWidget.setTabOrder(close.button(QDialogButtonBox.StandardButton.Close), self.status)

    def _read_request(self) -> _Request:
        first, second = self.before.currentIndex(), self.after.currentIndex()
        if first == second or min(first, second) < 0:
            raise ValueError(tr("saved_distinct"))
        before, after = self._scans[first].scan, self._scans[second].scan
        if before.partial or after.partial:
            raise ValueError(tr("saved_incomplete"))
        if (before.root is None) != (after.root is None):
            raise ValueError(tr("saved_scope"))
        limit = self.depth.value()
        depth = comparison_depth(before, after, max_depth=None if limit < 0 else limit)
        minimum = exact_bytes(self.minimum.text(), self.units.currentText()) or 0
        filters = ChangeFilter(self.kind.currentData(), minimum, self.path.text())
        return _Request(before, after, depth, self.breakdown.isChecked(), filters,
                        growth=self._limits.get((first, second), GrowthPreview()))

    def _remember_selection(self) -> None:
        # Filter edits can clear the visible model on each keystroke. Hold the
        # original selection until the next successful preview in the same scope.
        scope = (self.before.currentIndex(), self.after.currentIndex(), self.depth.value(), self.breakdown.isChecked())
        if self._scope != scope:
            self._selection = ChangeSelection()
            self._scope = scope
        elif self.model.rowCount():
            self._selection = ChangeSelection.capture(self.table, self.model)

    def _changed(self) -> None:
        self._remember_selection()
        for combo in (self.before, self.after):
            combo.setToolTip(combo.currentData(Qt.ItemDataRole.ToolTipRole) or "")
        self.model.set_rows([])
        self.summary.clear()
        try:
            self._request = self._read_request()
        except ValueError as error:
            self._request = None
            self.status.setText(str(error))
        else:
            self._show_summary(self._request)
            self.status.setText(tr("saved_pending"))
        self._update_buttons()

    def _show_summary(self, request: _Request) -> None:
        unit = self.model.unit
        before, after = request.before.size, request.after.size
        text = tr("saved_summary", before=format_size(before, unit), after=format_size(after, unit),
                  change=format_change(after - before, unit))
        if request.depth is not None:
            text += "   " + tr("changes_depth", depth=str(request.depth))
        if request.growth.checks:
            text += "   " + request.growth.summary()
        self.summary.setText(text)

    def _comparison_inputs(self) -> ReportInputs:
        """Keep every loaded scan and limit file safe, including those of the other pairs."""
        limits = (source for draft in self._limits.values() for source in draft.inputs)
        return tuple(dict.fromkeys((*self._sources, *limits)))

    def _remember_limits(self, first: int, second: int, preview: GrowthPreview,
                         reverse: tuple[GrowthCheck, ...]) -> None:
        if preview.rules:
            self._limits[first, second] = preview
            self._limits[second, first] = replace(preview, checks=reverse)
        else:
            self._limits.pop((first, second), None)
            self._limits.pop((second, first), None)

    def _edit_limits(self) -> None:
        request = self._request
        if request is None or self._closed or self._current is not None:
            return
        first, second = self.before.currentIndex(), self.after.currentIndex()
        paths = selected_change_paths(self.table, self.model) if request.before.root is not None else ()
        dialog = SavedGrowthDialog(request.before, request.after, request.growth, self,
                                   selected=paths, sources=self._comparison_inputs())
        try:
            if not dialog.exec() or request is not self._request or self._closed or self._current is not None:
                return
            if dialog.preview is request.growth:
                return
            self._remember_limits(first, second, dialog.preview, dialog.reverse)
            # Checking a limit cannot change the preview, sort order or selection.
            self._request = replace(request, growth=dialog.preview)
            self._show_summary(self._request)
        finally:
            dialog.deleteLater()

    def _update_buttons(self) -> None:
        idle = self._current is None and not self._closed
        self._controls.setEnabled(idle)
        self.limits.setEnabled(self._request is not None)
        self.apply.setEnabled(self._request is not None)
        self.csv.setEnabled(idle and self.model.rowCount() > 0)
        self.html.setEnabled(idle and self._request is not None and self._request.preview is not None)
        self.stop.setVisible(not idle)
        self.stop.setEnabled(self._current is not None and not self._current.cancel.is_set())

    def _swap(self) -> None:
        first = self.before.currentIndex()
        self.before.setCurrentIndex(self.after.currentIndex())
        self.after.setCurrentIndex(first)
        self._apply()

    def _reset(self) -> None:
        self.path.clear()
        self.minimum.clear()
        self.units.setCurrentIndex(0)
        self.kind.setCurrentIndex(0)
        self.depth.setValue(-1)
        self.breakdown.setChecked(False)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self._apply()

    def _apply(self) -> None:
        self._start(None)

    def _export(self) -> None:
        request = self._request
        target, sources = choose_report(self, tr("saved_csv"), "changes.csv", tr("csv_filter"))
        if target and request is self._request and self.model.rowCount():
            self._start(target, sources)

    def _export_page(self, shared: bool) -> None:
        request = self._request
        target, sources = choose_change_page(self, shared)
        if target and request is self._request and request is not None and request.preview is not None:
            self._start(target, sources, html="shared" if shared else "full")

    def _start(self, target: str | None, sources: ReportInputs = (), *, html: _PageMode | None = None) -> None:
        if self._closed or self._current is not None or self._request is None:
            return
        if target is None:
            self._remember_selection()
            self._request = replace(self._request, preview=None)
            self.model.set_rows([])
            self.status.setText(tr("changes_running"))
        else:
            sources += self._comparison_inputs()
            self.status.setText(tr("export_running", path=os.path.normpath(target)))
        worker = _ComparisonWorker(self._request, target, sources, self, html=html)
        worker.finished.connect(self._finished)
        worker.finished.connect(worker.deleteLater)
        self._current = worker
        self._update_buttons()
        worker.start()

    def _stop(self) -> None:
        if self._current is not None:
            self._current.cancel.set()
            self.stop.setEnabled(False)
            self.status.setText(tr("saved_stopping"))

    @Slot()
    def _finished(self) -> None:
        worker, self._current = self._current, None
        if self._closed or worker is None:
            return
        if worker.request is self._request:
            self._show_result(worker)
        self._update_buttons()

    def _show_result(self, worker: _ComparisonWorker) -> None:
        report, target = worker.report, worker.target
        if report is not None and target is not None:
            count = len(report.rows) if worker.html else report.count
            self.status.setText(tr("export_done", count=format_count(count), path=os.path.normpath(target)))
        elif worker.error_key is not None and not worker.cancel.is_set():
            self.status.setText(tr(worker.error_key, reason=worker.reason))
        elif report is None or worker.cancel.is_set():
            self.status.setText(tr("saved_stopped"))
        else:
            self._request = replace(worker.request, preview=report)
            self.model.set_rows(report.rows)
            restored = self._selection.restore(self.table, self.model)
            self._selection = ChangeSelection()
            if restored is not None:
                self.table.scrollTo(restored)
            self.status.setText(tr("saved_matches", shown=format_count(len(report.rows)),
                                   count=format_count(report.count)))

    def shutdown(self, *, wait: bool = True) -> None:
        """Ignore late replies and cancel the running comparison or export."""
        self._closed = True
        for editor in self.findChildren(SavedGrowthDialog):
            if editor.isVisible():
                editor.reject()
        self.shutdown_dialogs(wait=wait)
        if self._current is not None:
            self._current.cancel.set()
            if wait:
                wait_for(self._current)

    def done(self, result: int) -> None:
        """Keep processing window events until the worker joins."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
