"""Read-only attribution and drilldown. Hand only exact live suggestions to the parent review."""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialogButtonBox, QHeaderView, QLabel, QPushButton, QSpinBox,
    QTableView, QTabWidget, QVBoxLayout, QWidget,
)

from je_file_tree.core.app_storage import StorageRow
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.formatting import format_change, format_count, format_size, format_time
from je_file_tree.core.history import ScanHistory
from je_file_tree.core.node import Node
from je_file_tree.core.programs import Program
from je_file_tree.core.storage_attribution import AppUsage, StoragePart, attribute_storage
from je_file_tree.core.storage_growth import Growth, growth_by_app, recent_growth
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog

_LOG = logging.getLogger(__name__)


def _bytes(key: str, attr: str, model: _TableModel) -> Column:
    return Column(key, lambda r: format_size(getattr(r, attr), model.unit), lambda r: getattr(r, attr), numeric=True)


class AppModel(_TableModel[AppUsage]):
    """Application totals and component columns."""

    def __init__(self, parent):
        self.changes: dict[str, int] = {}
        super().__init__(parent)

    def _growth(self, app):
        return format_change(self.changes[app.app], self.unit) if app.app in self.changes else tr("size_unknown")

    @staticmethod
    def _path(app):
        if app.unmatched_profile:
            return tr("usage_unmatched")
        return app.installation or tr("size_unknown")

    def build_columns(self) -> tuple[Column[AppUsage], ...]:
        return (
            Column("cache_app", lambda r: r.app, lambda r: r.app),
            _bytes("column_size", "size", self),
            *(_bytes("storage_" + key, key, self) for key in ("binary", "cache", "data", "other")),
            Column("usage_growth", self._growth, lambda r: self.changes.get(r.app, float("-inf")), numeric=True),
            Column("usage_install", self._path, self._path, tip=self._path),
        )


class LocationModel(_TableModel[StoragePart]):
    """Rows cover disjoint subsets of files even when paths overlap."""

    def build_columns(self) -> tuple[Column[StoragePart], ...]:
        return (
            Column("cache_app", lambda r: r.app, lambda r: r.app),
            _bytes("column_size", "size", self),
            Column("storage_kind", lambda r: tr(r.kind), lambda r: tr(r.kind)),
            _bytes("history_logical", "named", self),
            _bytes("column_allocated", "allocated", self),
            Column("column_files", lambda r: format_count(r.files), lambda r: r.files, numeric=True),
            Column("column_path", lambda r: r.node.path, lambda r: r.node.path, tip=lambda r: r.node.path),
        )


class GrowthModel(_TableModel[Growth]):
    """History contains named logical sizes only."""

    def build_columns(self) -> tuple[Column[Growth], ...]:
        return (
            Column("column_path", lambda r: r.folder.path, lambda r: r.folder.path, tip=lambda r: r.folder.path),
            Column("column_change", lambda r: format_change(r.change, self.unit), lambda r: r.change, numeric=True),
            _bytes("column_before", "before", self),
            _bytes("column_now", "after", self),
        )


class AttributionWorker(QThread):
    """Perform one on-demand inventory, optionally reading local history for the selected root."""

    def __init__(self, root: Node, rows: list[StorageRow], policy: CleanupPolicy,
                 history: ScanHistory | None, parent: QWidget, *, programs: tuple[Program, ...] = ()) -> None:
        super().__init__(parent)
        self.root, self.rows, self.policy, self.history = root, rows, policy, history
        self.programs = programs
        self.cancel = threading.Event()
        self.apps: list[AppUsage] | None = None
        self.growth = None
        self.groups: dict[str, list[Growth]] = {}
        self.changes = {}
        self.start_at = self.end = None
        self.error = ""

    def run(self) -> None:
        """Finish both reports on a bounded reader before publication."""
        try:
            with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
                if not admitted:
                    return
                self.apps = attribute_storage(self.root, self.rows, self.policy, self.cancel, programs=self.programs)
                if self.apps is not None and not self.cancel.is_set():
                    candidates = {row.node for row in self.rows if not row.informational}
                    self.growth = recent_growth(self.root, self.policy, candidates, self.history, self.cancel,
                                                start=self.start_at, now=self.end)
                    self.groups = growth_by_app(self.apps, self.growth, self.cancel)
                    self.changes = {name: sum(row.change for row in rows) for name, rows in self.groups.items()}
        except Exception as error:  # noqa: BLE001 - GUI worker terminal boundary
            _LOG.exception("Storage attribution failed")
            self.error = str(error) or type(error).__name__


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class StorageBreakdown(WorkerDialog):
    """Inspect recognized stores, then return either a navigation request or visible cleanup targets."""

    def __init__(self, worker: AttributionWorker, unit: str, partial: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("storage_report"))
        self.worker = worker
        worker.setParent(self)
        self.unit = unit
        self.focus_node: Node | None = None
        self.requested: list[Node] = []
        self.tabs = QTabWidget()
        self.summary = _label(tr("history_reading"))
        self.apps = self._table(AppModel(self), (220, 130, 160, 130, 140, 150, 175, 390))
        self.apps.horizontalHeader().moveSection(6, 2)
        app_page = QWidget()
        app_layout = QVBoxLayout(app_page)
        self.unmatched = QCheckBox(tr("usage_unmatched_filter"))
        self.unmatched.toggled.connect(self._filter_apps)
        app_layout.addWidget(self.unmatched)
        app_layout.addWidget(_label(tr("usage_app_hint")))
        app_layout.addWidget(self.apps, 1)
        self.tabs.addTab(app_page, tr("storage_apps"))
        self.locations = self._table(LocationModel(self), (150, 120, 145, 135, 125, 100, 400))
        self.growth = self._table(GrowthModel(self), (435, 135, 135, 135))
        self.growth.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._locations_page()
        self._growth_page()
        self.detail = QPushButton(tr("storage_details"))
        self.show_tree = QPushButton(tr("reclaim_show"))
        self.review = QPushButton()
        self._layout(partial)
        self.tabs.currentChanged.connect(self._update)
        self.detail.clicked.connect(self._drill)
        self.apps.activated.connect(self._drill)
        self.show_tree.clicked.connect(self._show_tree)
        self.locations.activated.connect(self._show_tree)
        self.growth.activated.connect(self._show_tree)
        self.review.clicked.connect(self._request_review)
        self._update()
        fit_window(self, 1020, 630)
        self.worker.finished.connect(self._loaded)
        self.worker.start()

    def _layout(self, partial: bool) -> None:
        layout = dialog_body(self)
        layout.addWidget(_label(tr("storage_hint") + (" " + tr("special_partial") if partial else "")))
        layout.addWidget(self.summary)
        layout.addWidget(self.tabs, 1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText(tr("budget_close"))
        close.rejected.connect(self.reject)
        for button in (self.detail, self.show_tree, self.review):
            button.setAutoDefault(False)
        layout.addWidget(DialogRow(self.detail, self.show_tree, self.review, close, stretch=3))

    def _locations_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.app = QComboBox()
        self.kind = QComboBox()
        for chooser, key in ((self.app, "cache_app"), (self.kind, "storage_kind")):
            chooser.setAccessibleName(tr(key))
            chooser.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            chooser.setMinimumContentsLength(12)
        layout.addWidget(DialogRow(self.app, self.kind, stretch=0))
        layout.addWidget(self.locations, 1)
        self.tabs.addTab(page, tr("storage_locations"))

    def _growth_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.period = _label(tr("history_reading"))
        self.growth_app = QComboBox()
        self.growth_app.setAccessibleName(tr("usage_ranking"))
        self.growth_app.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.growth_app.setMinimumContentsLength(12)
        self.growth_app.addItem(tr("storage_all"))
        self.growth_app.setEnabled(False)
        self.growth_app.currentIndexChanged.connect(self._choose_growth)
        self.only_growth = QCheckBox(tr("storage_increases"))
        self.only_growth.setChecked(True)
        self.minimum = QSpinBox()
        self.minimum.setRange(0, 2_000_000_000)
        self.minimum.setAccessibleName(tr("storage_minimum"))
        self.minimum.valueChanged.connect(self._filter_growth)
        self.only_growth.toggled.connect(self._filter_growth)
        layout.addWidget(self.period)
        layout.addWidget(_label(tr("storage_history_hint")))
        layout.addWidget(DialogRow(_label(tr("usage_ranking")), self.growth_app, stretch=1))
        layout.addWidget(DialogRow(self.only_growth, _label(tr("storage_minimum")), self.minimum, stretch=1))
        layout.addWidget(self.growth, 1)
        self.tabs.addTab(page, tr("storage_growth"))

    def _table(self, model: _TableModel, widths: tuple[int, ...]) -> QTableView:
        table = QTableView()
        model.unit = self.unit
        table.setModel(model)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        table.setSortingEnabled(True)
        table.sortByColumn(1, Qt.DescendingOrder)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        for i, width in enumerate(widths):
            table.setColumnWidth(i, text_scaled(width))
        table.selectionModel().selectionChanged.connect(self._update)
        install_copy(table)
        return table

    def _loaded(self) -> None:
        if self.worker.cancel.is_set():
            return
        apps = self.worker.apps
        if self.worker.error or apps is None:
            self.summary.setText(tr("task_failure", reason=self.worker.error))
            self.period.setText(tr("storage_baseline"))
            return
        self.apps.model().changes = self.worker.changes
        self._filter_apps()
        self.summary.setText(tr("storage_total", size=format_size(sum(app.size for app in apps), self.unit),
                                count=format_count(len(apps))))
        self.app.addItem(tr("storage_all"))
        self.kind.addItem(tr("largest_show_all"))
        for app in sorted(apps, key=lambda a: a.app.casefold()):
            self.app.addItem(app.app, app.app)
        for kind in sorted({part.kind for app in apps for part in app.parts}, key=tr):
            self.kind.addItem(tr(kind), kind)
        self.app.currentIndexChanged.connect(self._filter)
        self.kind.currentIndexChanged.connect(self._filter)
        self._filter()
        report = self.worker.growth
        if report is not None:
            changes = self.worker.changes
            for name in sorted(self.worker.groups, key=lambda n: (-changes[n], n.casefold())):
                if self.worker.groups[name]:
                    self.growth_app.addItem(f"{format_change(changes[name], self.unit)}  {name}", name)
            self.growth_app.setEnabled(self.growth_app.count() > 1)
            self.period.setText(tr("storage_period", start=format_time(report.start), end=format_time(report.end),
                                   change=format_change(report.difference, self.unit)))
        else:
            self.period.setText(tr("storage_baseline"))
        self._filter_growth()
        self._update()

    def _filter_apps(self):
        apps = self.worker.apps or []
        self.apps.model().set_rows([a for a in apps if a.unmatched_profile] if self.unmatched.isChecked() else apps)
        self._update()

    def _filter(self) -> None:
        app, kind = self.app.currentData(), self.kind.currentData()
        self.locations.model().set_rows([part for row in self.worker.apps or () if not app or row.app == app
                                         for part in row.parts if not kind or part.kind == kind])
        self._update()

    def _choose_growth(self) -> None:
        # Show decreases too so the rows reconcile with the selected net change.
        if self.growth_app.currentData() is not None and self.only_growth.isChecked():
            self.only_growth.setChecked(False)
        else:
            self._filter_growth()

    def _filter_growth(self) -> None:
        report = self.worker.growth
        if report is not None and self.worker.isFinished():
            threshold = self.minimum.value() << 20 if self.only_growth.isChecked() else float("-inf")
            self.minimum.setEnabled(self.only_growth.isChecked())
            name = self.growth_app.currentData()
            rows = report.rows if name is None else self.worker.groups.get(name, ())
            self.growth.model().set_rows([r for r in rows if r.change >= threshold])
        self._update()

    def _row(self) -> AppUsage | Growth | StoragePart | None:
        table = (self.apps, self.locations, self.growth)[self.tabs.currentIndex()]
        rows = table.selectionModel().selectedRows()
        return table.model().row_at(rows[0].row()) if rows else None

    def _targets(self) -> list[Node]:
        row = self._row()
        if isinstance(row, Growth):
            return list(row.candidates)
        if isinstance(row, StoragePart):
            return [row.node] if row.candidate else []
        return []

    def _update(self) -> None:
        at_apps = self.tabs.currentIndex() == 0
        self.detail.setVisible(at_apps)
        self.detail.setEnabled(self._row() is not None)
        self.show_tree.setVisible(not at_apps)
        self.show_tree.setEnabled(self._row() is not None)
        self.review.setVisible(not at_apps)
        targets = self._targets()
        self.review.setText(tr("storage_candidates", count=format_count(len(targets))))
        self.review.setEnabled(bool(targets) and self.worker.root.path is not None)
        for button in (self.detail, self.show_tree, self.review):
            button.setMinimumWidth(button.minimumSizeHint().width())

    def _drill(self) -> None:
        row = self._row()
        if isinstance(row, AppUsage):
            self.kind.setCurrentIndex(0)
            self.app.setCurrentIndex(self.app.findData(row.app))
            self.tabs.setCurrentIndex(1)

    def _show_tree(self) -> None:
        row = self._row()
        if isinstance(row, (Growth, StoragePart)):
            self.focus_node = row.folder if isinstance(row, Growth) else row.node
            self.accept()

    def _request_review(self) -> None:
        targets = self._targets()
        if targets and self.worker.root.path is not None:
            self.requested = targets
            self.accept()

    def shutdown(self, *, wait: bool = True) -> None:
        """Ignore late estimates and release the worker before the source can be modified."""
        self.worker.cancel.set()
        if wait:
            wait_for(self.worker)

    def done(self, result: int) -> None:
        """Retain the modal guard until the inventory has stopped."""
        if not self.defer_done(result):
            super().done(result)
