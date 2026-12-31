"""Project and managed-store inventories, sharing the application's reviewed Trash workflow."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialogButtonBox, QLabel,
                              QPushButton, QWidget)

from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.formatting import format_byte_share, format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.projects import (
    MAX_LOCATIONS, PROJECT_KINDS, Project, ProjectIndex, ProjectInventory, ProjectQuery, Projects,
)
from je_file_tree.gui.delegates import PathTailDelegate, ShareBarDelegate
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body, stack_widgets
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.inventory_export import InventoryExport, project_locations_writer, project_writer
from je_file_tree.gui.inventory_filters import InventoryFilters
from je_file_tree.gui.inventory_tables import InventorySplit, PathTable
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.project_locations import LocationPanel
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import WorkerDialog, queue_worker, retire_worker
from je_file_tree.gui.tables import Column, TableSortProxy, _TableModel
from je_file_tree.gui.tree_model import NODE_ROLE, SHARE_ROLE
from je_file_tree.gui.window_fit import fit_window

_RANKS = {"size": ("column_size", 7), "generated": ("project_generated", 4),
          "reviewable": ("project_review_size", 10), "git": ("project_git", 3),
          "generated-share": ("project_share", 9), "other": ("project_other", 2), "allocated": ("column_allocated", 5)}


def _kind_name(kind: str) -> str:
    return tr("project_git_kind" if kind == "git" else "project_" + kind)


class ProjectFilters(InventoryFilters):
    """Search all detected projects before the worker retains the largest matching rows."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, "project_filter_path", "project_minimum")
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr("project_kind"))
        self.kind.addItem(tr("project_all_kinds"), "")
        for kind in sorted(PROJECT_KINDS, key=lambda value: _kind_name(value).casefold()):
            self.kind.addItem(_kind_name(kind), kind)
        self.rank = QComboBox()
        self.rank.setAccessibleName(tr("project_rank"))
        self.rank.setToolTip(tr("project_rank_tip"))
        for order, (title, _column) in _RANKS.items():
            self.rank.addItem(tr(title), order)
        self.reviewable = QCheckBox(tr("project_review_only"))
        self.reviewable.setToolTip(tr("project_review_only_tip"))
        self.reviewable.setAccessibleDescription(self.reviewable.toolTip())
        self.reviewable.toggled.connect(self.changed)
        self.arrange((self.kind, self.reviewable), (QLabel(tr("project_rank")), self.rank))
        self.kind.currentIndexChanged.connect(self.changed)
        self.rank.currentIndexChanged.connect(self.changed)

    def reset(self) -> None:
        """Restore the default query and rank."""
        super().reset()
        self.kind.setCurrentIndex(0)
        self.rank.setCurrentIndex(0)
        self.reviewable.setChecked(False)

    def query(self) -> ProjectQuery:
        """Return validated limits in bytes, without rounding the requested minimum."""
        kind = self.kind.currentData()
        return ProjectQuery((kind,) if kind else (), self.minimum_bytes(), self.rank.currentData(),
                            self.path.text().strip(),
                            reviewable_only=self.reviewable.isChecked())


class ProjectsModel(_TableModel[Project]):
    """Known source/other, Git and generated logical bytes, plus recorded allocation and coverage."""

    def build_columns(self) -> Sequence[Column[Project]]:
        """Project/store path, kinds, known breakdown, disk estimate and incomplete flag."""
        return (Column("project_path", lambda row: row.node.path, lambda row: row.node.path,
                       tip=lambda row: row.node.path),
                Column("project_kind", lambda row: ", ".join(map(_kind_name, row.kinds)),
                       lambda row: ", ".join(map(_kind_name, row.kinds)).casefold()),
                Column("project_other", lambda row: format_size(row.other, self.unit), lambda row: row.other,
                       numeric=True),
                Column("project_git", lambda row: format_size(row.git, self.unit), lambda row: row.git, numeric=True),
                Column("project_generated", lambda row: format_size(row.generated, self.unit),
                       lambda row: row.generated, numeric=True),
                Column("column_allocated", lambda row: format_size(row.node.allocated, self.unit),
                       lambda row: row.node.allocated, numeric=True),
                Column("project_coverage", lambda row: tr("project_partial" if row.incomplete else "project_recorded"),
                       lambda row: row.incomplete),
                Column("column_size", lambda row: format_size(row.node.size, self.unit),
                       lambda row: row.node.size, numeric=True),
                Column("project_reviewable", lambda row: format_count(row.reviewable.count),
                       lambda row: row.reviewable.count, numeric=True),
                Column("project_share", lambda row: format_byte_share(row.generated, row.node.size),
                       lambda row: row.generated_share, numeric=True, tip=lambda _row: tr("project_share_tip")),
                Column("project_review_size", lambda row: format_size(row.reviewable.size, self.unit),
                       lambda row: row.reviewable.size, numeric=True,
                       tip=lambda row: format_size(row.reviewable.size, "B")))

    def extra_data(self, row: Project, role: int) -> Any:
        """Allow activation to select the scanned project node in the main tree."""
        if role == SHARE_ROLE:
            return row.generated_share
        return row.node if role == NODE_ROLE else None


class ProjectsWorker(QThread):
    """Survey recorded project data and current policy/coverage without accessing files."""

    ready = Signal(object, object)

    def __init__(self, source: ProjectInventory | ProjectIndex, query: ProjectQuery, parent: QWidget) -> None:
        super().__init__(parent)
        self.source, self.query, self.cancel = source, query, threading.Event()

    def run(self) -> None:
        """Emit only a complete, uncanceled inventory."""
        if isinstance(self.source, ProjectIndex):
            result = self.source.collect(query=self.query, cancel=self.cancel)
        else:
            result = self.source.collect(query=self.query, cancel=self.cancel, build_index=True)
        if result is not None and not self.cancel.is_set():
            self.ready.emit(self, result)


class ProjectsDialog(WorkerDialog):
    """Review eligible generated entries only through MainWindow.move_to_trash."""

    selected = Signal(object)
    review_requested = Signal(object)

    def __init__(self, root: Node, unit: str, policy: CleanupPolicy, *, partial: bool = False,
                 coverage: Coverage | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_projects"))
        fit_window(self, 1280, 650)
        self._closed = False
        self._source = ProjectInventory(root, policy, partial, coverage, location_limit=MAX_LOCATIONS)
        self._index: ProjectIndex | None = None
        self.filters = ProjectFilters(self)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(250)
        self._delay.timeout.connect(self._start)
        self.filters.changed.connect(self._schedule)
        self.model = ProjectsModel(self)
        self.model.unit = unit
        self.proxy = TableSortProxy(self)
        self.proxy.setSourceModel(self.model)
        self.view = PathTable()
        self.view.setModel(self.proxy)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSortingEnabled(True)
        self._columns()
        self.view.setAccessibleName(tr("action_projects"))
        install_copy(self.view)
        self.view.activated.connect(self._select)
        self.view.selectionModel().currentChanged.connect(self._buttons)
        tables = self._tables(unit)
        hint = QLabel(tr("project_hint"))
        hint.setWordWrap(True)
        self.status = QLabel(tr("project_reading"))
        self.status.setWordWrap(True)
        self.review = QPushButton(tr("project_review"))
        self.review.setAutoDefault(False)
        self.review.setEnabled(False)
        self.review.clicked.connect(self.review_generated)
        self.stop_button = QPushButton(tr("action_stop"))
        self.stop_button.setAutoDefault(False)
        self.stop_button.clicked.connect(self._stop_or_restart)
        actions = self._actions()
        widgets = (hint, self.filters, tables, self.status, self.export_csv.notice, self.locations_csv.notice, actions)
        stack_widgets(dialog_body(self), widgets, tables)
        self._start()

    def _actions(self) -> DialogRow:
        self.export_csv = InventoryExport("project_export", "projects.csv", self)
        self.locations_csv = InventoryExport("project_locations_export", "project-locations.csv", self)
        self.locations_csv.setToolTip(tr("project_locations_export_tip"))
        self.export_csv.busy_changed.connect(self.locations_csv.set_peer_busy)
        self.locations_csv.busy_changed.connect(self.export_csv.set_peer_busy)
        for button in (self.export_csv, self.locations_csv):
            button.busy_changed.connect(self.filters.setDisabled)
            button.busy_changed.connect(self._buttons)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setAutoDefault(False)
        close.rejected.connect(self.reject)
        return DialogRow(self.details, self.export_csv, self.locations_csv, self.review, self.stop_button,
                         close, stretch=5)

    def _exporting(self) -> bool:
        return self.export_csv.worker is not None or self.locations_csv.worker is not None

    def _tables(self, unit: str) -> InventorySplit:
        self.details = QPushButton(tr("project_locations"))
        self.details.setAutoDefault(False)
        self.details.setCheckable(True)
        self.details.setEnabled(False)
        self.details.setToolTip(tr("project_locations_tip"))
        self.locations = LocationPanel(unit, self)
        self.locations.view.activated.connect(self._select)
        split = InventorySplit(self.view, self.locations)
        self.locations.hide()
        self.details.toggled.connect(self._toggle_locations)
        return split

    def _toggle_locations(self, visible: bool) -> None:
        self.locations.setVisible(visible)
        self.details.setText(tr("project_locations_hide" if visible else "project_locations"))
        self._buttons()

    def _columns(self) -> None:
        self.view.verticalHeader().hide()
        self.view.setWordWrap(False)
        header = self.view.horizontalHeader()
        for position, column in enumerate((0, 1, 7, 4, 9, 10, 8, 3, 2, 5, 6)):
            header.moveSection(header.visualIndex(column), position)
        for column, width in enumerate((278, 120, 94, 86, 112, 96, 103, 90, 95, 96, 103)):
            self.view.setColumnWidth(column, max(text_scaled(width), header.sectionSizeHint(column)))
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setItemDelegateForColumn(0, PathTailDelegate(self.view))
        self.view.setItemDelegateForColumn(9, ShareBarDelegate(self.view))

    def _schedule(self) -> None:
        if self._closed:
            return
        self.worker.cancel.set()
        self.model.set_rows([])
        self.export_csv.offer(None)
        self.locations_csv.offer(None)
        self._buttons()
        self.stop_button.setText(tr("action_stop"))
        self.stop_button.setEnabled(True)
        self.stop_button.show()
        self.status.setText(tr("project_reading"))
        self._delay.start()

    def _start(self) -> None:
        if self._closed:
            return
        try:
            query = self.filters.query()
        except ValueError as error:
            self.status.setText(str(error))
            self.stop_button.setEnabled(False)
            self.stop_button.hide()
            return
        if previous := getattr(self, "worker", None):
            previous.cancel.set()
            retire_worker(previous, self)
        self.view.sortByColumn(_RANKS[query.order][1], Qt.SortOrder.DescendingOrder)
        worker = ProjectsWorker(self._index or self._source, query, self)
        self.worker = worker
        worker.ready.connect(self._received)
        queue_worker(worker, lambda: self.worker is worker and not worker.cancel.is_set(), self)

    def _received(self, worker: ProjectsWorker, result: Projects) -> None:
        if worker is self.worker:
            self._show(result)

    def _show(self, result: Projects) -> None:
        if self._closed or self.worker.cancel.is_set():
            return
        self._index = result.index
        self.model.set_rows(result.rows)
        text = tr("project_summary", shown=format_count(len(result.rows)), count=format_count(result.count),
                  matched=format_count(result.matched))
        totals, unit = result.totals, self.model.unit
        if totals.scopes:
            text += " " + tr("project_totals", scopes=format_count(totals.scopes), size=format_size(totals.size, unit),
                             generated=format_size(totals.generated, unit), git=format_size(totals.git, unit))
            text += " " + tr("project_review_summary", count=format_count(totals.review_count),
                             size=format_size(totals.review_size, unit))
        if result.incomplete:
            text += " " + tr("special_partial")
        self.status.setText(text)
        restricted = self.worker.query.reviewable_only
        self.details.setToolTip(tr("project_review_only_tip" if restricted else "project_locations_tip"))
        self.locations_csv.setToolTip(tr("project_review_only_tip" if restricted else "project_locations_export_tip"))
        self.export_csv.offer(project_writer(self._source, self.worker.query, result) if result.rows else None)
        self.locations_csv.offer(project_locations_writer(self._source, self.worker.query, result)
                                 if totals.location_count else None)
        self.stop_button.setEnabled(False)
        self.stop_button.hide()
        self._buttons()

    def _chosen(self) -> Project | None:
        if self._closed or self.worker.cancel.is_set():
            return None
        index = self.view.currentIndex()
        return self.model.row_at(self.proxy.mapToSource(index).row()) if index.isValid() else None

    def _buttons(self) -> None:
        row = self._chosen()
        idle = not self._exporting()
        self.details.setEnabled(idle and (self.details.isChecked() or row is not None and bool(row.locations)))
        self.locations.show_project(row if self.details.isChecked() else None)
        self.review.setEnabled(idle and row is not None and bool(row.reviewable.nodes))
        label, tip = tr("project_review"), ""
        if row is not None:
            review = row.reviewable
            shown, count = format_count(len(review.nodes)), format_count(review.count)
            if len(review.nodes) < review.count:
                label = tr("project_review_largest", shown=shown)
                selected = sum(node.size for node in review.nodes)
                tip = tr("project_review_subset", shown=shown, count=count,
                         total=format_size(review.size, self.model.unit), size=format_size(selected, self.model.unit))
            else:
                tip = tr("project_review_count", shown=shown, count=count)
        self.review.setText(label)
        self.review.setToolTip(tip)
        self.review.setAccessibleDescription(tip)

    def _select(self, index) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node) and not self._closed and not self.worker.cancel.is_set() and not self._exporting():
            self.selected.emit(node)
            self.accept()

    def _stop_or_restart(self) -> None:
        if self.worker.cancel.is_set() and not self._delay.isActive():
            self._schedule()
        else:
            self.stop()

    def review_generated(self) -> None:
        """Close this view and ask the central queue to review at most 1,000 eligible entries."""
        row = self._chosen()
        if row is None or not row.reviewable.nodes or self._exporting():
            return
        self.accept()
        self.review_requested.emit(list(row.reviewable.nodes))

    def stop(self) -> None:
        """Cancel the inventory and leave no incomplete result enabled for review."""
        self._delay.stop()
        self.worker.cancel.set()
        self.export_csv.offer(None)
        self.locations_csv.offer(None)
        self._buttons()
        self.stop_button.setText(tr("project_refresh"))
        self.stop_button.setEnabled(True)
        self.stop_button.show()
        self.status.setText(tr("scan_cancelled"))

    def shutdown(self, *, wait: bool = True) -> None:
        """Reject late replies and join before the modal view is destroyed."""
        self._closed = True
        self._index = None
        self._delay.stop()
        self.export_csv.shutdown(wait=wait)
        self.locations_csv.shutdown(wait=wait)
        for worker in self.findChildren(ProjectsWorker):
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def done(self, result: int) -> None:
        """Qt: finish only after the recorded-data worker ends."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
