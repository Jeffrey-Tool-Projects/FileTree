"""Session notifications and period comparisons from saved scan headers."""

from __future__ import annotations

from dataclasses import dataclass
import json
from datetime import datetime
from threading import Event

from PySide6.QtCore import QDate, QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialogButtonBox, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QTabWidget, QWidget,
)
from shiboken6 import isValid

from je_file_tree.core.export import export_table_csv
from je_file_tree.core.formatting import format_change, format_size
from je_file_tree.core.history import ScanHistory
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.home_dashboard import Growth, GrowthWorker, local_period
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.report_output import ReportInputs, choose_report, report_owner, target_check
from je_file_tree.gui.scan_worker import ExportWorker, wait_for
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog, after_threads


@dataclass(frozen=True, slots=True)
class Notice:
    when: datetime
    key: str
    detail: str
    size: int | None = None
    change: int | None = None

    def cells(self, unit: str) -> tuple[str, ...]:
        return (self.when.strftime("%Y-%m-%d %H:%M:%S"), tr(self.key, detail=self.detail),
                format_size(self.size, unit) if self.size is not None else "—",
                format_change(self.change, unit) if self.change is not None else "—")


MAX_NOTICES = 200
_MAX_DETAIL = 1024
_MAX_ARCHIVE = 2_000_000
_ARCHIVE = "background_notices_v1"
_KINDS = {"background_mounted", "background_error", "background_warning", "background_canceled",
          "background_saved_partial", "background_saved",
          "activity_growth", "automation_over_budget", "automation_cleanup_alert",
          "capacity_temp_notice", "capacity_surge_notice"}


def save_notices(settings: QSettings, notices: tuple[Notice, ...]) -> None:
    """Persist only the latest bounded events when explicitly requested."""
    if not notices:
        settings.remove(_ARCHIVE)
        return
    rows = [(n.when.isoformat(), n.key, n.detail[:_MAX_DETAIL], n.size, n.change)
            for n in notices[-MAX_NOTICES:] if n.key in _KINDS]
    data = json.dumps(rows)
    while len(data) > _MAX_ARCHIVE:
        rows = rows[1:]
        data = json.dumps(rows)
    settings.setValue(_ARCHIVE, data)


def read_notices(settings: QSettings) -> tuple[Notice, ...]:
    """Treat history as display data. Unknown keys and malformed records cannot affect scheduling."""
    data = settings.value(_ARCHIVE, "[]")
    if not isinstance(data, str) or len(data) > _MAX_ARCHIVE:
        return ()
    try:
        rows = json.loads(data)
        if not isinstance(rows, list) or len(rows) > MAX_NOTICES:
            return ()
        result = []
        for row in rows:
            if not isinstance(row, list):
                return ()
            stamp, key, detail, size, change = row
            if (key not in _KINDS or not isinstance(detail, str) or len(detail) > _MAX_DETAIL
                    or any(v is not None and (type(v) is not int or abs(v) >= 2**96) for v in (size, change))):
                return ()
            result.append(Notice(datetime.fromisoformat(stamp), key, detail, size, change))
        return tuple(result)
    except (ValueError, TypeError, RecursionError, OverflowError):
        return ()


def _table(*keys: str) -> QTableWidget:
    table = QTableWidget(0, len(keys))
    table.setHorizontalHeaderLabels([tr(key) for key in keys])
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.verticalHeader().hide()
    table.horizontalHeader().setStretchLastSection(True)
    table.setWordWrap(False)
    install_copy(table)
    return table


def _populate(table: QTableWidget, rows: list[tuple[str, ...]]) -> None:
    table.setRowCount(len(rows))
    for row, cells in enumerate(rows):
        for column, text in enumerate(cells):
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            table.setItem(row, column, item)
    table.resizeColumnsToContents()
    for column in range(table.columnCount()):
        table.setColumnWidth(column, min(440, max(100, table.columnWidth(column))))


class ActivityDialog(WorkerDialog):
    """Read-only reports for this session and recent or scheduled roots, without rescanning."""

    cleared = Signal()

    def __init__(self, notices: tuple[Notice, ...], roots: tuple[str, ...], store: ScanHistory | None,
                 unit: str, parent: QWidget, *, reports: list[tuple[str, ...]] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("activity_title"))
        self.store, self.roots, self.unit = store, roots, unit
        self.worker: GrowthWorker | None = None
        self._writer: ExportWorker | None = None
        self._write_cancel: Event | None = None
        self._closing = False
        self.tabs = QTabWidget()
        self.events = _table("history_time", "activity_event", "history_logical", "trend_change")
        _populate(self.events, [notice.cells(unit) for notice in reversed(notices)])
        self.tabs.addTab(self.events, tr("activity_event"))
        self.compare = _table("column_path", "history_logical", "trend_change", "activity_daily",
                              "activity_weekly", "activity_monthly", "trend_start", "trend_end")
        self.tabs.addTab(self.compare, tr("activity_compare"))
        if reports is not None:
            self.summaries = _table("history_time", "column_path", "automation_coverage", "history_logical",
                                    "trend_change", "automation_count", "automation_bytes")
            _populate(self.summaries, reports)
            self.tabs.addTab(self.summaries, tr("automation_reports"))
        self.period = QComboBox()
        for days, key in ((7, "dash_week"), (30, "trend_period_30"), (90, "trend_period_90")):
            self.period.addItem(tr(key), days)
        self.period.setAccessibleName(tr("trend_period"))
        self.period.currentIndexChanged.connect(self._load)
        self.export = QPushButton(tr("activity_export"))
        self.export.clicked.connect(self._export)
        self.clear_events = QPushButton(tr("auto_clear"))
        self.clear_events.clicked.connect(self._clear)
        self.output = QLabel()
        self.output.setTextFormat(Qt.PlainText)
        self.output.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.output.setWordWrap(True)
        self.output.hide()
        self.status = QLabel()
        self.status.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = dialog_body(self)
        layout.addWidget(self.tabs)
        layout.addWidget(self.status)
        layout.addWidget(self.output)
        layout.addWidget(DialogRow(self.period, self.export, self.clear_events, buttons, stretch=3))
        self.tabs.currentChanged.connect(self._page)
        self._message = "dash_empty"
        self._page()
        fit_window(self, 1060, 560)

    def _clear(self) -> None:
        choice = QMessageBox.question(self, tr("auto_clear"), tr("auto_clear_prompt"))
        if choice == QMessageBox.Yes and not self._closing:
            self.cleared.emit()
            self.events.setRowCount(0)
            self._status()

    def _page(self) -> None:
        comparing = self.tabs.currentWidget() is self.compare
        self.period.setVisible(comparing)
        if comparing and self.worker is None and not self.compare.rowCount():
            self._load()
        self._status()

    def _status(self) -> None:
        page = self.tabs.currentWidget()
        self.export.setEnabled(not self._closing and self._write_cancel is None and bool(page.rowCount()))
        self.clear_events.setVisible(page is self.events and bool(page.rowCount()))
        self.status.setText(tr(self._message) if page is self.compare else
                            "" if page.rowCount() else tr("activity_none"))

    def _load(self) -> None:
        if self._closing:
            return
        self.compare.setRowCount(0)
        if self.store is None or not self.roots:
            self._message = "dash_disabled" if self.store is None else "dash_empty"
            self._status()
            return
        self.period.setEnabled(False)
        self._message = "dash_loading"
        self._status()
        start, end = local_period(QDate.currentDate(), self.period.currentData())
        worker = GrowthWorker(self.store, self.roots, start, end, self)
        self.worker = worker
        worker.ready.connect(lambda rows: self._display(worker, rows))
        worker.failed.connect(lambda: self._display(worker, None))
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._finished(worker), self))
        worker.start()

    def _display(self, worker: GrowthWorker, rows: tuple[Growth, ...] | None) -> None:
        if self.worker is not worker or worker.cancel.is_set():
            return
        self._message = "dash_unavailable" if rows is None else "activity_note" if rows else "dash_empty"
        data = [(row.root, format_size(row.size, self.unit), format_change(row.change, self.unit),
                 *(format_change(round(row.daily * days), self.unit) for days in (1, 7, 30)),
                 row.first.astimezone().strftime("%Y-%m-%d %H:%M"), row.last.astimezone().strftime("%Y-%m-%d %H:%M"))
                for row in rows or ()]
        known = {row.root for row in rows or ()}
        data.extend((root, tr("trend_unknown"), *("—",) * 6) for root in self.roots if root not in known)
        _populate(self.compare, data)
        self._status()

    def _finished(self, worker: GrowthWorker) -> None:
        if self.worker is worker:
            self.worker = None
            self.period.setEnabled(True)
        worker.deleteLater()

    def _report_inputs(self, requested: ReportInputs) -> ReportInputs:
        """The workspace owns this dialog directly. Its current tab collects sources from every tab."""
        parent = self.parentWidget()
        owner = report_owner(getattr(parent, "current", parent))
        return owner._report_inputs(requested) if owner is not None else requested

    def _export(self) -> None:
        if self._closing or self._write_cancel is not None:
            return
        table = self.tabs.currentWidget()
        columns = range(table.columnCount())
        header = [table.horizontalHeaderItem(column).text() for column in columns]
        rows = [[table.item(row, column).text() for column in columns] for row in range(table.rowCount())]
        cancel = self._write_cancel = Event()
        self.export.setEnabled(False)
        target, sources = choose_report(self, tr("activity_export"), "FileTree.csv", tr("csv_filter"))
        if not target:
            self._write_cancel = None
            if isValid(self) and not self._closing:
                self._status()
            return
        check = target_check(target, sources)
        worker = ExportWorker(lambda: export_table_csv(header, rows, check() or target, cancel=cancel), self)
        self._writer = worker
        worker.failed.connect(self._export_failed)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._export_finished(worker), self))
        worker.start()

    def _export_failed(self, reason: str) -> None:
        if not self._closing:
            QMessageBox.warning(self, self.windowTitle(), tr("export_failed", reason=reason))

    def _export_finished(self, worker: ExportWorker) -> None:
        self._writer = None
        self._write_cancel = None
        if not self._closing:
            self._status()
        worker.deleteLater()

    def shutdown(self, *, wait: bool = True) -> None:
        """Cancel both jobs and any nested prompts before the dialog can be released."""
        self._closing = True
        if self._write_cancel is not None:
            self._write_cancel.set()
        if self.worker is not None:
            self.worker.cancel.set()
        self.shutdown_dialogs(wait=wait)
        if wait:
            for worker in (self.worker, self._writer):
                if worker is not None:
                    wait_for(worker)

    def done(self, result: int) -> None:
        if not self.defer_done(result):
            super().done(result)
