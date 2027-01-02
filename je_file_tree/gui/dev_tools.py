"""What development tools keep in the scan, with their own commands to copy; nothing here runs or removes."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QModelIndex, QObject, QSignalBlocker, QSortFilterProxyModel, QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QTableView,
    QWidget,
)

from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.dev_tools import ToolQuery, ToolUse, dev_tools
from je_file_tree.core.formatting import format_byte_share, format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import paced_entries
from je_file_tree.gui.delegates import PathTailDelegate, ShareBarDelegate
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body, stack_widgets
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.inventory_export import InventoryExport, store_writer
from je_file_tree.gui.inventory_filters import InventoryFilters
from je_file_tree.gui.inventory_tables import InventoryDetails, InventorySplit, PathTable
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import SORT_ROLE, Column, _TableModel, comparable
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE, SHARE_ROLE
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog, queue_worker, retire_worker

# Sorting 20,000 store paths in the GUI took 75 ms on Windows, 100,000 took 393 ms.
_BACKGROUND_SORT = 4096
_COVERAGE_COLUMN = 3
_SHARE_COLUMN = 4


class StoreFilters(InventoryFilters):
    """Filter the recorded store list without starting another scan or running any commands."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, "dev_tools_filter_path", "dev_tools_filter_minimum")
        self.tool = QComboBox()
        self.tool.setAccessibleName(tr("dev_tools_tool"))
        self.tool.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.tool.addItem(tr("dev_tools_all"), "")
        self.tool.currentIndexChanged.connect(self.changed)
        self.arrange((self.tool,))
        self.setEnabled(False)

    def load(self, found: list[ToolUse]) -> None:
        """Offer just the tools found in the original scan, independent of later filters."""
        with QSignalBlocker(self.tool):
            self.tool.clear()
            self.tool.addItem(tr("dev_tools_all"), "")
            for group in sorted(found, key=lambda use: use.tool.name.casefold()):
                self.tool.addItem(group.tool.name, group.tool.key)
        self.setEnabled(bool(found))

    def reset(self) -> None:
        """Restore every recorded location."""
        super().reset()
        self.tool.setCurrentIndex(0)

    def query(self) -> ToolQuery:
        """Capture the current filters, using a per-store logical byte threshold."""
        tool = self.tool.currentData()
        return ToolQuery(tools=(tool,) if tool else (), path=self.path.text().strip(),
                         min_store_size=self.minimum_bytes())


class DevToolsModel(_TableModel[ToolUse]):
    """One row per tool."""

    partial = False

    def build_columns(self) -> Sequence[Column[ToolUse]]:
        """Tool, sizes, number of stores and the tool's own commands."""
        return (Column("dev_tools_tool", lambda row: row.tool.name, lambda row: row.tool.name.lower()),
                Column("column_size", lambda row: format_size(row.size, self.unit), lambda row: row.size,
                       numeric=True),
                Column("column_allocated", lambda row: format_size(row.allocated, self.unit),
                       lambda row: row.allocated, numeric=True),
                Column("dev_tools_stores", lambda row: format_count(len(row.nodes)), lambda row: len(row.nodes),
                       numeric=True),
                Column("dev_tools_inspect", lambda row: row.tool.inspect, lambda row: row.tool.inspect),
                Column("dev_tools_clean", _clean, _clean),
                Column("project_coverage", lambda row: _status(self.partial or row.incomplete),
                       lambda row: self.partial or row.incomplete))

    def extra_data(self, row: ToolUse, role: int) -> Any:
        """The largest store for selection and a short preview before opening the full list."""
        if role == NODE_ROLE:
            return row.nodes[0]
        if role == Qt.ItemDataRole.ToolTipRole:
            paths = [node.path or node.name for node in row.nodes[:8]]
            if len(row.nodes) > len(paths):
                paths.append("…")
            return "\n".join(paths)
        return None


def _status(incomplete: bool) -> str:
    return tr("project_partial" if incomplete else "project_recorded")


class _StoreSort(QThread):
    """Sort captured ordinals, using immutable inputs independent of the current selection."""

    ready = Signal(object, object)

    def __init__(self, nodes: list[Node], previous: Sequence[int], value: Callable[[Node], Any],
                 reverse: bool, parent: QObject) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()
        self.nodes, self.previous = nodes, previous
        self.value, self.reverse = value, reverse

    def run(self) -> None:
        """Prepare keys in bounded batches. Equal values retain the previous visible order."""
        keys: list[Any] = [None] * len(self.nodes)
        for row in paced_entries(self.previous, self.cancel):
            keys[row] = comparable(self.value(self.nodes[row]))
        if self.cancel.is_set():
            return
        order = sorted(self.previous, key=keys.__getitem__, reverse=self.reverse)
        if not self.cancel.is_set():
            self.ready.emit(self, order)


class StoreModel(_TableModel[Node]):
    """Individual folders for the selected development tool, including partial locations."""

    sort_changed = Signal()

    def __init__(self, unit: str, partial: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self.unit = unit
        self._partial = partial
        self._incomplete: set[Node] = set()
        self._size = 0
        self._use: ToolUse | None = None
        self._sorter: _StoreSort | None = None

    def show_tool(self, use: ToolUse | None) -> None:
        """Replace the locations and their coverage together on each tool selection."""
        if use is self._use:
            return
        self._use = use
        self._incomplete = use.incomplete_nodes if use is not None else set()
        self._size = use.size if use is not None else 0
        self.set_rows(use.nodes if use is not None else [])

    @property
    def sorting(self) -> bool:
        """Whether the latest order is still being calculated."""
        return self._sorter is not None

    def _sort_value(self, column: int) -> Callable[[Node], Any]:
        # Do not capture mutable model state in the worker.
        if column == _COVERAGE_COLUMN:
            partial, incomplete = self._partial, self._incomplete
            return lambda node: partial or node in incomplete
        if column == _SHARE_COLUMN:
            size = self._size
            return lambda node: node.size / size if size else 0.0
        return self.columns()[column].sort_value

    def _sorted_order(self, column: int, order: Qt.SortOrder, rows: Sequence[int]) -> Sequence[int]:
        self._stop_sort()
        if column < 0 or len(rows) < _BACKGROUND_SORT:
            return super()._sorted_order(column, order, rows)
        worker = _StoreSort(self._rows, rows, self._sort_value(column), order == Qt.SortOrder.DescendingOrder, self)
        self._sorter = worker
        worker.ready.connect(self._ordered)
        self.sort_changed.emit()
        queue_worker(worker, lambda: self._sorter is worker and not worker.cancel.is_set(), self)
        return rows

    def _stop_sort(self) -> None:
        if self._sorter is not None:
            self._sorter.cancel.set()
            retire_worker(self._sorter, self)
            self._sorter = None
            self.sort_changed.emit()

    def _ordered(self, worker: _StoreSort, order: list[int]) -> None:
        if self._sorter is worker and not worker.cancel.is_set():
            self._sorter = None
            retire_worker(worker, self)
            self._apply_order(order)
            self.sort_changed.emit()

    def shutdown(self, *, wait: bool) -> None:
        """Cancel pending orders before the dialog releases the recorded tree."""
        self._stop_sort()
        if wait:
            for worker in self.findChildren(_StoreSort):
                wait_for(worker)

    def _unknown(self, node: Node) -> bool:
        return self._partial or node in self._incomplete

    def _share(self, node: Node) -> float:
        return node.size / self._size if self._size else 0.0

    def build_columns(self) -> Sequence[Column[Node]]:
        """Path, known logical bytes, allocation estimate and coverage."""
        return (Column("column_path", lambda node: node.path, lambda node: node.path.casefold()),
                Column("column_size", lambda node: format_size(node.size, self.unit), lambda node: node.size,
                       numeric=True),
                Column("column_allocated", lambda node: format_size(node.allocated, self.unit),
                       lambda node: node.allocated, numeric=True),
                Column("project_coverage", lambda node: _status(self._unknown(node)), self._unknown),
                Column("dev_tools_store_share", lambda node: format_byte_share(node.size, self._size), self._share,
                       numeric=True))

    def extra_data(self, row: Node, role: int) -> Any:
        """Keep navigation bound to the exact recorded node after sorting."""
        if role == NODE_ROLE:
            return row
        if role == SHARE_ROLE:
            return self._share(row)
        return row.path if role == Qt.ItemDataRole.ToolTipRole else None


def _clean(row: ToolUse) -> str:
    return row.tool.clean or tr("dev_tools_automatic")


class DevToolsWorker(QThread):
    """Survey the recorded tree off the GUI thread; a cancelled survey emits nothing."""

    ready = Signal(object, bool)

    def __init__(self, root: Node, parent: QWidget, *, coverage: Coverage | None = None) -> None:
        super().__init__(parent)
        self.root, self.cancel = root, threading.Event()
        self.coverage = coverage

    def run(self) -> None:
        """Emit what was found if the survey completed."""
        coverage = self.coverage if self.coverage is not None else coverage_of(self.root, cancel=self.cancel)
        if coverage is None:
            return
        result = dev_tools(self.root, cancel=self.cancel, coverage=coverage)
        if result is not None and not self.cancel.is_set():
            self.ready.emit(result, not coverage.complete)


class StoreFilterWorker(QThread):
    """Recalculate coverage and usage over the recorded store nodes off the GUI thread."""

    ready = Signal(object, object)

    def __init__(self, source: list[ToolUse], query: ToolQuery, parent: QWidget) -> None:
        super().__init__(parent)
        self.source, self.query, self.cancel = source, query, threading.Event()

    def run(self) -> None:
        """Publish results only after the entire query finishes."""
        result = self.query.select(self.source, cancel=self.cancel)
        if result is not None and not self.cancel.is_set():
            self.ready.emit(self, result)


class DevToolsDialog(WorkerDialog):
    """Read-only: copy a command to run it yourself, or double-click to select the largest store in the tree."""

    selected = Signal(object)

    def __init__(self, root: Node, unit: str, *, partial: bool = False, coverage: Coverage | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_dev_tools"))
        fit_window(self, 1180, 670)
        self._partial, self._closed = partial, False
        self._source: list[ToolUse] = []
        self._incomplete = self._restricted = self._pending = False
        self._last_tool = ""
        self._filter: StoreFilterWorker | None = None
        self.filters = StoreFilters(self)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(200)
        self._delay.timeout.connect(self._start_filter)
        self.filters.changed.connect(self._schedule)
        self._tools_table(unit, partial)
        self.store_model = StoreModel(unit, partial, self)
        locations = self._locations()
        self.store_model.sort_changed.connect(self._store_caption)
        hint = QLabel(tr("dev_tools_hint"))
        hint.setWordWrap(True)
        self.status = QLabel(tr("dev_tools_reading"))
        self.status.setWordWrap(True)
        self.copy_inspect = QPushButton(tr("dev_tools_copy_inspect"))
        self.copy_clean = QPushButton(tr("dev_tools_copy_clean"))
        self.export_csv = InventoryExport("dev_tools_export", "dev-tools.csv", self)
        self.export_csv.busy_changed.connect(self.filters.setDisabled)
        self.copy_inspect.clicked.connect(lambda: self._copy(lambda use: use.tool.inspect))
        self.copy_clean.clicked.connect(lambda: self._copy(lambda use: use.tool.clean))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        for button in (self.copy_inspect, self.copy_clean):
            button.setAutoDefault(False)
        buttons.button(QDialogButtonBox.StandardButton.Close).setAutoDefault(False)
        row = DialogRow(self.export_csv, self.copy_inspect, self.copy_clean, buttons, stretch=3)
        stack_widgets(dialog_body(self), (hint, self.filters, locations, self.status, self.export_csv.notice, row),
                      locations)
        self._update_buttons()
        self.worker = DevToolsWorker(root, self, coverage=coverage)
        self.worker.ready.connect(self._show)
        self.worker.start()

    def _tools_table(self, unit: str, partial: bool) -> None:
        self.model = DevToolsModel(self)
        self.model.unit = unit
        self.model.partial = partial
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setSourceModel(self.model)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setSortingEnabled(True)
        self.view.verticalHeader().hide()
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.view.setAccessibleName(tr("action_dev_tools"))
        self.view.activated.connect(self._select)
        self.view.horizontalHeader().moveSection(6, 4)
        for column, width in enumerate((125, 100, 110, 80, 230, 265, 130)):
            self.view.setColumnWidth(column, text_scaled(width))
        self.view.horizontalHeader().setStretchLastSection(True)
        install_copy(self.view)
        self.view.selectionModel().currentChanged.connect(self._update_buttons)

    def _locations(self) -> InventorySplit:
        self.store_label = QLabel(tr("dev_tools_locations"))
        self.stores = PathTable()
        self.stores.setModel(self.store_model)
        self.stores.setAccessibleName(tr("dev_tools_stores"))
        self.stores.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.stores.setSortingEnabled(True)
        self.stores.verticalHeader().hide()
        self.stores.setItemDelegateForColumn(0, PathTailDelegate(self.stores))
        self.stores.setItemDelegateForColumn(4, ShareBarDelegate(self.stores))
        self.stores.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        self.stores.activated.connect(self._select)
        self.stores.horizontalHeader().moveSection(4, 2)
        for column, width in enumerate((110, 120, 130, 143), start=1):
            self.stores.setColumnWidth(column, text_scaled(width))
        install_copy(self.stores)
        panel = InventoryDetails()
        panel.set_content(self.store_label, self.stores)
        return InventorySplit(self.view, panel)

    def _show(self, found: list[ToolUse], incomplete: bool = False) -> None:
        if self._closed or self.worker.cancel.is_set():
            return
        self._source = found
        self._incomplete = self._partial or incomplete or any(use.incomplete for use in found)
        self.filters.load(found)
        self._display(found, restricted=False)

    def _schedule(self) -> None:
        if self._closed or not self._source:
            return
        if selected := self._chosen():
            self._last_tool = selected.tool.key
        self._pending = True
        if self._filter is not None:
            self._filter.cancel.set()
            retire_worker(self._filter, self)
            self._filter = None
        self.export_csv.offer(None)
        self.model.set_rows([])
        self._update_buttons()
        self.status.setText(tr("dev_tools_reading"))
        self._delay.start()

    def _start_filter(self) -> None:
        if self._closed:
            return
        try:
            query = self.filters.query()
        except ValueError as error:
            self.status.setText(str(error))
            return
        if query == ToolQuery():
            self._display(self._source, restricted=False)
            return
        worker = StoreFilterWorker(self._source, query, self)
        self._filter = worker
        worker.ready.connect(self._received)
        queue_worker(worker, lambda: self._filter is worker and not worker.cancel.is_set(), self)

    def _received(self, worker: StoreFilterWorker, result: list[ToolUse]) -> None:
        if not self._closed and self._filter is worker and not worker.cancel.is_set():
            self._filter = None
            retire_worker(worker, self)
            self._display(result, restricted=True)

    def _describe(self, groups: list[ToolUse]) -> str:
        if not groups:
            return tr("dev_tools_no_match" if self._restricted else "dev_tools_none")
        allocated = format_size(sum(use.allocated for use in groups), self.model.unit)
        if not self._restricted:
            return tr("dev_tools_summary", count=format_count(len(groups)), size=allocated)
        return tr("dev_tools_filtered", shown=format_count(sum(len(use.nodes) for use in groups)),
                  total=format_count(sum(len(use.nodes) for use in self._source)), count=format_count(len(groups)),
                  size=format_size(sum(use.size for use in groups), self.model.unit), allocated=allocated)

    def _display(self, groups: list[ToolUse], *, restricted: bool) -> None:
        self._restricted = restricted
        self.model.set_rows(groups)
        self._pending = False
        self._summary = self._describe(groups) + (" " + tr("special_partial") if self._incomplete else "")
        write = store_writer(groups, partial=self._partial, incomplete=self._incomplete) if groups else None
        self.export_csv.offer(write)
        for row, use in enumerate(groups):
            if use.tool.key == self._last_tool or (restricted and len(groups) == 1):
                self.view.setCurrentIndex(self.proxy.mapFromSource(self.model.index(row, 0)))
                break
        self._update_buttons()

    def _chosen(self) -> ToolUse | None:
        if self._closed or self._pending:
            return None
        index = self.view.currentIndex()
        return self.model.row_at(self.proxy.mapToSource(index).row()) if index.isValid() else None

    def _update_buttons(self) -> None:
        use = self._chosen()
        self.copy_inspect.setEnabled(use is not None)
        self.copy_clean.setEnabled(use is not None and bool(use.tool.clean))
        self.store_model.show_tool(use)
        self._store_caption()
        if not self._pending and hasattr(self, "_summary"):
            self.status.setText(self._summary)

    def _store_caption(self) -> None:
        use = self._chosen()
        if use is None:
            self.store_label.setText(tr("dev_tools_locations"))
            return
        label = "dev_tools_filtered_for" if self._restricted else "dev_tools_locations_for"
        if self.store_model.sorting:
            label = "dev_tools_sorting"
        self.store_label.setText(tr(label, tool=use.tool.name, count=format_count(len(use.nodes))))

    def _copy(self, command) -> None:
        use = self._chosen()
        if use is not None and command(use):
            QApplication.clipboard().setText(command(use))
            self.status.setText(self._summary + " " + tr("dev_tools_copied", command=command(use)))

    def _select(self, index: QModelIndex) -> None:
        if self._closed or self._pending:
            return
        node = index.data(NODE_ROLE)
        if isinstance(node, Node) and self.export_csv.worker is None:
            self.selected.emit(node)
            self.accept()

    def shutdown(self, *, wait: bool = True) -> None:
        """Invalidate queued replies and join the owned worker before destruction."""
        self._closed = True
        self._delay.stop()
        self.store_model.shutdown(wait=wait)
        self.export_csv.shutdown(wait=wait)
        self.worker.cancel.set()
        for worker in self.findChildren(StoreFilterWorker):
            worker.cancel.set()
            if wait:
                wait_for(worker)
        if wait:
            wait_for(self.worker)

    def done(self, result: int) -> None:
        """Join background work before closing."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
