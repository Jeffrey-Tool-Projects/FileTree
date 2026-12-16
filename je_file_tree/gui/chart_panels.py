"""The modification-time heat map on the file ages page and the growth heat map of a folder trend."""

from __future__ import annotations

import threading
import time
from datetime import datetime

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from je_file_tree.core.formatting import format_change, format_count, format_size
from je_file_tree.core.heatmaps import DAYS, GrowthGrid, ModifiedHeatmap, growth_grid, modified_heatmap
from je_file_tree.core.node import Node
from je_file_tree.core.trends import HistoryTrend
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.insight_charts import HeatmapData, HeatmapWidget
from je_file_tree.gui.scan_worker import wait_for


class _HeatmapWorker(QThread):
    ready = Signal(object)

    def __init__(self, root: Node, now: float, parent: QWidget) -> None:
        super().__init__(parent)
        self._root, self._now = root, now
        self.cancel = threading.Event()

    def run(self) -> None:
        result = modified_heatmap(self._root, self._now, cancel=self.cancel)
        if result is not None and not self.cancel.is_set():
            self.ready.emit(result)


def modified_data(heatmap: ModifiedHeatmap, unit: str) -> HeatmapData:
    """Weekday rows and week columns labelled by their Monday."""
    weekdays = tuple(tr(f"chart_weekday_{day}") for day in range(DAYS))
    weeks = tuple(heatmap.day(0, week).strftime("%m-%d") for week in range(heatmap.weeks))

    def describe(row: int, column: int, value: int | None) -> str:
        return tr("chart_modified_cell", day=heatmap.day(row, column).strftime("%Y-%m-%d"),
                  size=format_size(value or 0, unit), count=format_count(heatmap.counts[row][column]))

    return HeatmapData(weekdays, weeks, heatmap.sizes, describe)


def growth_data(grid: GrowthGrid, unit: str) -> HeatmapData:
    """Folder rows and scan columns; increases and decreases in two colours, unknown changes neutral."""
    def describe(row: int, column: int, value: int | None) -> str:
        change = tr("size_unknown") if value is None else format_change(value, unit)
        return tr("chart_growth_cell", folder=grid.folders[row], scan=grid.labels[column], change=change)

    return HeatmapData(grid.folders, grid.labels, grid.changes, describe, diverging=True)


def trend_growth(trend: HistoryTrend, limit: int = 12) -> GrowthGrid:
    """The growth grid of a trend's direct child folders (empty without two scans or kept sizes)."""
    labels = [datetime.fromisoformat(point.entry.saved).astimezone().strftime("%Y-%m-%d") for point in trend.points]
    return growth_grid(labels, trend.series, limit=limit)


class ModifiedPanel(QWidget):
    """Computes the heat map off the GUI thread the first time it is shown for a scan."""

    day_chosen = Signal(str)  # a local date, YYYY-MM-DD, whose changed files should be listed

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.chart = HeatmapWidget()
        self.chart.setAccessibleName(tr("chart_modified_title"))
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.chart.cell_chosen.connect(self._chosen)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel(tr("chart_modified_title"))
        layout.addWidget(title)
        layout.addWidget(self.chart, 1)
        layout.addWidget(self.caption)
        self.unit = "auto"
        self.result: ModifiedHeatmap | None = None
        self._root: Node | None = None
        self._worker: _HeatmapWorker | None = None

    def _chosen(self, row: int, column: int) -> None:
        """Describe the day and list its files (``day_chosen``); a day with nothing changed only describes it."""
        self.caption.setText(self.chart.text(row, column))
        if self.result is not None and self.result.counts[row][column]:
            self.day_chosen.emit(self.result.day(row, column).strftime("%Y-%m-%d"))

    def set_root(self, root: Node | None, unit: str) -> None:
        """Forget the previous scan; compute again when shown."""
        self.stop(wait=False)
        self._root, self.unit, self.result = root, unit, None
        self.chart.set_data(None)
        self.caption.setText(tr("chart_modified_waiting") if root is not None else "")
        if self.isVisible():
            self.compute()

    def showEvent(self, event) -> None:
        """Qt: start the walk the first time the page is visible."""
        super().showEvent(event)
        self.compute()

    def compute(self) -> None:
        """Start the walk for the current scan unless it is done or running."""
        if self._root is None or self.result is not None or self._worker is not None:
            return
        worker = self._worker = _HeatmapWorker(self._root, time.time(), self)
        worker.ready.connect(lambda result: self._show(worker, result))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()

    def _show(self, worker: _HeatmapWorker, result: ModifiedHeatmap) -> None:
        if worker is not self._worker:
            return
        self.result = result
        self.chart.set_data(modified_data(result, self.unit))
        self.caption.setText(tr("chart_modified_outside", older=format_size(result.older, self.unit),
                                future=format_size(result.future, self.unit),
                                unknown=format_size(result.unknown, self.unit)))

    def _finished(self, worker: _HeatmapWorker) -> None:
        if worker is self._worker:
            self._worker = None
        worker.deleteLater()

    def stop(self, *, wait: bool) -> None:
        """Cancel the walk; with ``wait`` also join it (before the window closes)."""
        worker = self._worker
        if worker is None:
            return
        worker.cancel.set()
        self._worker = None
        if wait:
            wait_for(worker)
