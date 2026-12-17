"""Application storage inventory. No removal action or Docker query runs on open."""

from __future__ import annotations

from collections import Counter
import sys
import threading
import time
from datetime import UTC, datetime, time as day_time, timedelta

from PySide6.QtCore import QDate, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDateEdit, QDialogButtonBox, QLabel, QLineEdit, QPushButton, QSpinBox, QTableView,
    QWidget,
)

from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.core.app_storage import StorageRow, app_storage
from je_file_tree.core.cleanup import CleanupGroup
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.formatting import format_count, format_size, format_time
from je_file_tree.core.node import Node
from je_file_tree.docker_usage import docker_storage
from je_file_tree.gui.storage_breakdown import AttributionWorker, StorageBreakdown
from je_file_tree.gui.history import configured_history
from je_file_tree.gui.cleanup_text import explanation, title
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.elided_label import ElidedLabel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.system_files import open_system_tool
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog, after_threads


def _rule(row: StorageRow) -> str:
    return tr(row.rule) if row.informational else title(row.rule)


def _app(row: StorageRow) -> str:
    return row.app or _rule(row)


class StorageModel(_TableModel[StorageRow]):
    def __init__(self, parent: QWidget, *, counted: bool):
        self.counted = counted
        super().__init__(parent)

    def build_columns(self) -> tuple[Column[StorageRow], ...]:
        counted = Column("column_accounted_size", lambda r: format_size(r.node.accounted_size, self.unit),
                         lambda r: r.node.accounted_size, numeric=True, tip=lambda _: tr("hard_links_hint"))
        return (
            Column("cache_app", _app, _app, tip=_app),
            *((counted,) if self.counted else ()),
            Column("column_size", lambda r: format_size(r.node.size, self.unit), lambda r: r.node.size, numeric=True),
            Column("review_rule", _rule, _rule, tip=_rule),
            Column("column_modified", lambda r: format_time(r.node.modified), lambda r: r.node.modified),
            Column("column_accessed", lambda r: format_time(r.node.accessed or 0), lambda r: r.node.accessed or 0),
            Column("column_path", lambda r: r.node.path, lambda r: r.node.path, tip=lambda r: r.node.path),
        )


class StorageWorker(QThread):
    def __init__(self, root: Node, groups: list[CleanupGroup], policy: CleanupPolicy, parent: QWidget):
        super().__init__(parent)
        self.root, self.groups, self.policy = root, groups, policy
        self.cancel = threading.Event()
        self.rows: list[StorageRow] | None = None

    def run(self) -> None:
        with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
            if not admitted:
                return
            self.rows = app_storage(self.root, self.groups, self.policy, self.cancel)


class DockerWorker(QThread):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.cancel = threading.Event()
        self.totals: dict[str, str] = {}

    def run(self) -> None:
        self.totals = docker_storage(self.cancel)


class CacheReportDialog(WorkerDialog):
    """Show app totals within the scan and optional global Docker usage separately."""

    selected = Signal(object)

    def __init__(self, root: Node, groups: list[CleanupGroup], policy: CleanupPolicy,
                 unit: str, partial: bool, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle(tr("cache_report"))
        fit_window(self, 940, 540)
        self._unit = unit
        self.partial = partial
        self.requested: list[Node] = []
        self.focus_node: Node | None = None
        self._details = {group.key: group.details for group in groups}
        self._rows: list[StorageRow] = []
        self.worker = StorageWorker(root, groups, policy, self)
        self.docker = DockerWorker(self)
        self.model = StorageModel(self, counted=root.accounting is not None)
        self.model.unit = unit
        self.apps = QComboBox()
        self.apps.setAccessibleName(tr("cache_app"))
        self.apps.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("cache_filter"))
        self.search.setClearButtonEnabled(True)
        self.minimum = QSpinBox()
        self.minimum.setRange(0, 100000000)
        self.minimum.setAccessibleName(tr("cache_min"))
        self.days = QSpinBox()
        self.days.setRange(0, 36500)
        self.days.setAccessibleName(tr("policy_age"))
        self.limit = QSpinBox()
        self.limit.setRange(0, 100000000)
        self.limit.setAccessibleName(tr("budget_limit"))
        self.limit.setSpecialValueText("—")
        self.limit.setSuffix(" MB")
        self._total = 0
        self.status = QLabel(tr("cleanup_running"))
        self.path = ElidedLabel()
        self.path.hide()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.table = self._table()
        self.query = QPushButton(tr("cache_docker"))
        self.query.setAutoDefault(False)
        self.query.clicked.connect(self._query)
        self.docker_status = QLabel()
        self.docker_status.setWordWrap(True)
        self.docker.finished.connect(lambda: after_threads((self.docker,), self._docker_done, self))
        self._layout(partial)
        self.worker.finished.connect(self._loaded)
        self.worker.start()

    def _layout(self, partial: bool) -> None:
        self.breakdown = QPushButton(tr("storage_report"))
        self.breakdown.setAutoDefault(False)
        self.breakdown.setEnabled(False)
        self.breakdown.clicked.connect(self._breakdown)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout = dialog_body(self)
        hint = QLabel(" ".join([tr("cache_hint"), tr("cache_time"), tr("special_partial") if partial else ""]))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.apps.setMinimumContentsLength(14)
        layout.addWidget(DialogRow(self.apps, self.search, self.breakdown, stretch=1))
        self._period_controls(layout)
        layout.addWidget(DialogRow(QLabel(tr("policy_age")), self.days, QLabel(tr("cache_min")), self.minimum))
        self.excess = QLabel()
        self.excess.setWordWrap(True)
        layout.addWidget(DialogRow(QLabel(tr("budget_limit")), self.limit, self.excess, stretch=2))
        help_button = QPushButton(tr("cache_guide"))
        help_button.setAutoDefault(False)
        help_button.setCheckable(True)
        guide = QLabel("\n".join(tr("cache_" + key + "_help") for key in ("adobe", "personal", "npm", "storage")))
        guide.setWordWrap(True)
        guide.hide()
        help_button.toggled.connect(guide.setVisible)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.note)
        layout.addWidget(self.path)
        layout.addWidget(guide)
        if sys.platform == "win32":
            settings = QPushButton(tr("disks_tool_storage"))
            settings.setAutoDefault(False)
            settings.hide()
            help_button.toggled.connect(settings.setVisible)
            settings.clicked.connect(lambda: self._open_settings(guide))
            layout.addWidget(settings)
        layout.addWidget(DialogRow(self.query, self.docker_status, help_button, close, stretch=1))

    @staticmethod
    def _open_settings(guide: QLabel) -> None:
        if not open_system_tool("storage", ""):
            guide.setText(tr("system_tool_failed"))

    def _table(self) -> QTableView:
        table = QTableView()
        table.setModel(self.model)
        table.setSortingEnabled(True)
        table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        widths = [180, 110, 245, 160, 160, 480]
        if self.model.counted:
            widths.insert(1, 150)
            self.status.setToolTip(tr("hard_links_hint"))
        for index, width in enumerate(widths):
            table.setColumnWidth(index, text_scaled(width))
        table.selectionModel().selectionChanged.connect(self._summary)
        table.activated.connect(lambda index: self.selected.emit(self.model.row_at(index.row()).node))
        install_copy(table)
        return table

    def _loaded(self) -> None:
        if self.worker.cancel.is_set() or self.worker.rows is None:
            return
        self._rows = self.worker.rows
        self.breakdown.setEnabled(True)
        totals = Counter()
        for row in self._rows:
            totals[_app(row)] += row.node.accounted_size
        self.apps.addItem(tr("largest_show_all"))
        for app, size in totals.most_common():
            self.apps.addItem(f"{app} · {format_size(size, self._unit)}", app)
        self.apps.currentIndexChanged.connect(self._filter)
        self.search.textChanged.connect(self._filter)
        self.days.valueChanged.connect(self._filter)
        self.minimum.valueChanged.connect(self._filter)
        self.limit.valueChanged.connect(self._budget)
        self._filter()

    def _period_controls(self, layout):
        self.period = QComboBox()
        self.period.setAccessibleName(tr("usage_period"))
        for days in (1, 7, 30, 90):
            self.period.addItem(tr("usage_days", n=days), days)
        self.period.addItem(tr("usage_custom"), 0)
        today = QDate.currentDate()
        self.start_date = QDateEdit(today.addDays(-7))
        self.end_date = QDateEdit(today)
        for field, key in ((self.start_date, "usage_from"), (self.end_date, "usage_to")):
            field.setCalendarPopup(True)
            field.setAccessibleName(tr(key))
            field.hide()
        self.start_date.dateChanged.connect(self.end_date.setMinimumDate)
        self.end_date.dateChanged.connect(self.start_date.setMaximumDate)
        self.start_date.setMaximumDate(today)
        self.end_date.setMinimumDate(self.start_date.date())
        self.end_date.setMaximumDate(today)
        self.period.currentIndexChanged.connect(self._date_visibility)
        layout.addWidget(DialogRow(QLabel(tr("usage_period")), self.period, self.start_date, self.end_date))

    def _date_visibility(self) -> None:
        for field in (self.start_date, self.end_date):
            field.setVisible(self.period.currentData() == 0)

    def _breakdown(self) -> None:
        settings = getattr(self.parent(), "settings", None)
        store = configured_history(settings) if settings is not None else None
        panel = getattr(getattr(self.parent(), "results", None), "programs", None)
        programs = tuple(panel.model.rows()) if panel is not None and not panel.busy else ()
        worker = AttributionWorker(self.worker.root, self._rows, self.worker.policy, store, self, programs=programs)
        if days := self.period.currentData():
            worker.end = datetime.now(UTC)
            worker.start_at = worker.end - timedelta(days=days)
        else:
            worker.start_at = datetime.combine(self.start_date.date().toPython(), day_time.min).astimezone()
            last = self.end_date.date().toPython()
            worker.end = datetime.combine(last + timedelta(days=1), day_time.min).astimezone()
        dialog = StorageBreakdown(worker, self._unit, self.partial, self)
        try:
            accepted = dialog.exec() == dialog.DialogCode.Accepted
        finally:
            dialog.shutdown()
            dialog.deleteLater()
        if accepted and (dialog.focus_node is not None or dialog.requested):
            self.focus_node = dialog.focus_node
            self.requested = dialog.requested
            self.accept()

    def _filter(self) -> None:
        app = self.apps.currentData()
        query = self.search.text().strip().casefold()
        minimum = self.minimum.value() << 20
        days = self.days.value()
        cutoff = time.time() - days * 86400
        rows = [r for r in self._rows if r.node.accounted_size >= minimum and (not app or _app(r) == app)
                and (not query or query in r.node.path.casefold())
                and (not days or 0 < r.node.modified <= cutoff)]
        self._total = sum(r.node.accounted_size for r in rows)
        self._budget()
        self.model.set_rows(rows)
        self._summary()

    def _budget(self) -> None:
        limit = self.limit.value() << 20
        excess = max(0, self._total - limit)
        text = f"{tr('budget_excess')} · {format_size(excess, self._unit)}" if excess else tr("budget_within")
        self.excess.setText(text if limit else "")

    def _summary(self) -> None:
        items = [self.model.row_at(index.row()) for index in self.table.selectionModel().selectedRows()]
        size = sum(item.node.accounted_size for item in items)
        self.status.setText(tr("cache_totals", count=format_count(self.model.rowCount()),
                               size=format_size(self._total, self._unit),
                               selected=format_size(size, self._unit)))
        text = ""
        if len(items) == 1:
            row = items[0]
            text = _rule(row) if row.informational else explanation(row.rule, self._details[row.rule])
            self.path.setText(row.node.path)
        self.path.setVisible(bool(text))
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _query(self) -> None:
        if self.query.isEnabled() and not self.docker.cancel.is_set():
            self.query.setEnabled(False)
            self.docker_status.setText("…")
            self.docker.start()

    def _docker_done(self) -> None:
        if not self.docker.cancel.is_set():
            self.query.setEnabled(True)
            keys = {"Build Cache": "cache_docker_result", "Images": "usage_images",
                    "Containers": "usage_containers", "Local Volumes": "usage_volumes"}
            parts = [tr(keys[key], size=size) for key, size in self.docker.totals.items()]
            self.docker_status.setText(" · ".join(parts) or tr("cache_unavailable"))

    def shutdown(self, *, wait: bool = True) -> None:
        for worker in (self.worker, self.docker, *self.findChildren(AttributionWorker)):
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def done(self, result: int) -> None:
        if not self.defer_done(result):
            super().done(result)
