"""Retained outcomes with explicit re-review and ephemeral undo requests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from je_file_tree.gui import portable
from PySide6.QtCore import QStandardPaths, QThread, Qt, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialogButtonBox, QFileDialog, QLabel, QMessageBox, QPushButton, QTableView, QWidget,
)

from je_file_tree.core.cleanup_history import (
    PAGE_SIZE, ActionTotals, BatchSummary, CleanupHistory, export_history, summarise_history,
)
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.core.operation_journal import JournalRead, OperationJournal, OperationRecord, export_journal
from je_file_tree.gui.cleanup_text import batch_space, title
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.kept_undo import KEPT
from je_file_tree.gui.trash_retry import entry_at
from je_file_tree.gui.scan_worker import ExportWorker, wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import WorkerDialog
from je_file_tree.gui.window_fit import fit_window

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow

_HEADERS = ("journal_time", "journal_source", "journal_identity", "review_reason", "journal_result",
            "journal_detail", "journal_destination", "audit_history_logical")


def journal_folder() -> Path:
    """Only this application's data directory owns journal retention files."""
    return Path(portable.location(QStandardPaths.StandardLocation.AppLocalDataLocation)) / "journal"


class JournalWorker(QThread):
    """Read bounded retained audit segments away from the event loop."""

    ready = Signal(object, object)
    failed = Signal(str)
    restorable: frozenset[str] = frozenset()  # records whose item is still in the bin; set before ``ready``

    def __init__(self, journal: OperationJournal, parent: QWidget) -> None:
        super().__init__(parent)
        self._journal = journal

    def run(self) -> None:
        """Read latest events, preserving incomplete/corrupt visibility."""
        try:
            read = self._journal.recent(limit=None)
            history = summarise_history(read.records)
            self.restorable = KEPT.present()
            self.ready.emit(JournalRead(read.records[:PAGE_SIZE], read.invalid, read.unavailable), history)
        except OSError as error:
            self.failed.emit(str(error))


class RecentActions(WorkerDialog):
    """Show the latest 500 actions; exports contain metadata with redacted home prefixes."""

    def __init__(self, journal: OperationJournal, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_recent_actions"))
        fit_window(self, 1100, 600)
        self._read = JournalRead([])
        self._history = CleanupHistory()
        self._records: list[OperationRecord] = []
        self._exports: set[ExportWorker] = set()
        self.retry_request: OperationRecord | None = None
        self.undo_request: tuple[str, ...] = ()
        self._owner: MainWindow | None = None
        self.model = QStandardItemModel(self)
        self.model.setHorizontalHeaderLabels([tr(key) for key in _HEADERS])
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.selectionModel().currentRowChanged.connect(self._describe)
        self.view.setMinimumHeight(text_scaled(145))
        self.status = QLabel(tr("journal_reading"))
        self.totals = QLabel()
        self.batch = QLabel()
        self.period = QComboBox()
        self.period.setAccessibleName(tr("audit_history_period"))
        self.period.addItem(tr("audit_history_retained"), "")
        self.period.currentIndexChanged.connect(self._populate)
        self._build()
        self._worker = JournalWorker(journal, self)
        self._worker.ready.connect(self._show)
        self._worker.failed.connect(lambda reason: self.status.setText(tr("journal_read_failed", reason=reason)))
        self._worker.start()

    def _build(self) -> None:
        hint = QLabel(tr("journal_hint"))
        for label in (self.status, self.totals, self.batch, hint):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.export_button = QPushButton(tr("journal_export"))
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export)
        self.report = QPushButton(tr("audit_history_export"))
        self.report.setEnabled(False)
        self.report.clicked.connect(self.export_totals)
        self.retry = QPushButton(tr("audit_history_retry"))
        self.retry.setToolTip(tr("audit_history_retry_hint"))
        self.retry.setEnabled(False)
        self.retry.clicked.connect(self._retry)
        self.restore = QPushButton(tr("audit_history_restore_one"))
        self.restore.clicked.connect(lambda _checked=False: self._restore(self._restorable()[:1]))
        self.restore_batch = QPushButton()
        self.restore_batch.clicked.connect(lambda _checked=False: self._restore(self._restorable()[1:]))
        for button in (self.restore, self.restore_batch):
            button.setToolTip(tr("audit_history_restore_hint"))
            button.hide()
        self.undo_state = QLabel()
        self.undo_state.setWordWrap(True)
        self.undo_state.setTextFormat(Qt.TextFormat.PlainText)
        self.undo_state.hide()
        for button in (self.retry, self.restore, self.restore_batch, self.export_button, self.report):
            button.setAutoDefault(False)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = dialog_body(self)
        layout.addWidget(hint)
        layout.addWidget(DialogRow(QLabel(tr("audit_history_period")), self.period, stretch=1))
        layout.addWidget(self.totals)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.batch)
        layout.addWidget(self.undo_state)
        layout.addWidget(self.status)
        layout.addWidget(DialogRow(self.retry, self.restore, self.restore_batch))
        layout.addWidget(DialogRow(self.export_button, self.report, buttons, stretch=2))

    def enable_requests(self, window: MainWindow) -> None:
        """Allow only explicit requests: a fresh review, or putting back what FileTree moved since it started."""
        self._owner = window
        self._describe()

    def _restorable(self) -> tuple[str, ...]:
        """The selected record first, then its whole move; empty when the selected item cannot be put back."""
        row = self.view.currentIndex().row()
        if self._owner is None or not 0 <= row < len(self._records):
            return ()
        event = self._records[row]
        batch = tuple(key for key in KEPT.of_batch(event.batch) if key in self._worker.restorable)
        return (event.id, *batch) if event.id in batch else ()

    def _restore(self, records: tuple[str, ...]) -> None:
        if records:
            self.undo_request = records
            self.accept()

    def _describe_undo(self, event: OperationRecord | None) -> None:
        found = self._restorable()
        batch = len(found) - 1
        self.restore.setVisible(bool(found))
        self.restore_batch.setVisible(batch > 1)
        self.restore_batch.setText(tr("audit_history_restore", count=format_count(max(batch, 0))))
        moved = event is not None and event.outcome.status == "moved" and self._owner is not None
        self.undo_state.setVisible(moved)
        self.undo_state.setText(tr("audit_history_restorable" if found else "audit_history_gone") if moved else "")

    def _retry(self) -> None:
        row = self.view.currentIndex().row()
        if row < 0 or not self.retry.isEnabled() or self._owner is None:
            return
        event = self._records[row]
        if retry_node(self._owner, event) is None:
            self.status.setText(tr("audit_history_unavailable"))
            return
        self.retry_request = event
        self.accept()

    def _show(self, result: JournalRead, history: CleanupHistory) -> None:
        self._read, self._history = result, history
        for month in history.months:
            self.period.addItem(month, month)
        self.report.setEnabled(bool(history.batches))
        self._populate()

    def _populate(self) -> None:
        month = self.period.currentData()
        self.model.removeRows(0, self.model.rowCount())
        self._records = self._history.pages[month] if month else self._read.records
        totals = self._history.months[month] if month else self._history.total
        self.totals.setText(_totals(totals))
        for record in self._records:
            items = []
            for value in _cells(record):
                item = QStandardItem(value)
                item.setEditable(False)
                item.setToolTip(value)
                items.append(item)
            self.model.appendRow(items)
        self.view.setColumnWidth(0, text_scaled(210))
        self.view.setColumnWidth(1, text_scaled(270))
        self.view.setColumnWidth(4, text_scaled(180))
        self.export_button.setEnabled(bool(self._records))
        self.status.setText(tr("journal_summary", count=str(len(self._records)), invalid=str(self._read.invalid),
                               unavailable=str(self._read.unavailable)))
        if self._records:
            self.view.setCurrentIndex(self.model.index(0, 0))
        self._describe()

    def _describe(self) -> None:
        row = self.view.currentIndex().row()
        event = self._records[row] if 0 <= row < len(self._records) else None
        self.batch.setText(_batch(self._history.batches[event.batch]) if event else "")
        self.retry.setEnabled(self._owner is not None and event is not None and _can_retry(event))
        self._describe_undo(event)

    def export(self) -> None:
        """Export only the currently shown records, on an atomic-writing worker."""
        file, _ = QFileDialog.getSaveFileName(self, tr("journal_export"), "actions.csv", tr("csv_filter"))
        if file:
            records = self._records.copy()
            self._write(ExportWorker(lambda: export_journal(records, file), self))

    def export_totals(self) -> None:
        """Export the complete retained summary, monthly subtotals and individual batches."""
        file, _ = QFileDialog.getSaveFileName(self, tr("audit_history_export"), "cleanup.csv", tr("csv_filter"))
        if file:
            history = self._history
            self._write(ExportWorker(lambda: export_history(history, file), self))

    def _write(self, worker: ExportWorker) -> None:
        self._exports.add(worker)
        worker.done.connect(lambda _count: self.status.setText(tr("journal_exported")))
        worker.failed.connect(lambda reason: QMessageBox.warning(self, tr("journal_export"),
                                                               tr("export_failed", reason=reason)))
        worker.finished.connect(lambda: self._exports.discard(worker))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def done(self, result: int) -> None:
        """Wait for reads and atomic exports before destroying their dialog."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)

    def shutdown(self, *, wait: bool = True) -> None:
        """Join all current workers, including an export finishing after its dialog closes."""
        if wait:
            wait_for(self._worker)
        for worker in self._exports.copy():
            if wait:
                wait_for(worker)


def _cells(record: OperationRecord) -> tuple[str, ...]:
    """The shown texts of one record; a permanent deletion has its own reason, statuses and details."""
    outcome = record.outcome
    if record.reason in ("permanent_delete", "permanent_delete_read_only"):
        reason = tr("permanent_journal_reason" if record.reason == "permanent_delete"
                    else "permanent_journal_read_only")
        status = (tr(f"permanent_journal_{outcome.status}") if outcome.status in ("deleted", "partial")
                  else tr(f"journal_status_{outcome.status}"))
        detail = _record_text(f"permanent_skip_{outcome.detail}", outcome.detail) if outcome.detail else ""
    else:
        reason = (_cleanup_title(record.reason)
                  if record.reason.startswith("cleanup:") else
                  tr("journal_reason_undo" if record.reason == "undo" else
                     "journal_reason_put_back" if record.reason == "put_back" else
                     "journal_reason_duplicate_links" if record.reason == "duplicate_links" else
                     "journal_reason_compaction" if record.reason == "virtual_disk_compaction" else
                     "journal_reason_duplicates" if record.reason == "duplicates" else "review_manual"))
        status = _record_text(f"journal_status_{outcome.status}", outcome.status)
        detail = _record_text(f"trash_skip_{outcome.detail}", outcome.detail) if outcome.detail else ""
    if record.origins:
        labels = " · ".join(tr(source.value).rstrip(".…") for source in record.origins)
        reason = f"{reason} · {tr('queue_sources', labels=labels)}"
    return (record.timestamp, record.source, str(record.identity), reason, status, detail,
            outcome.destination or tr("size_unknown"), _size(record.logical))


def _cleanup_title(reason: str) -> str:
    try:
        return title(reason.removeprefix("cleanup:"))
    except KeyError:
        return reason  # Retained records can describe rules from a newer release.


def _size(value: int | None) -> str:
    return tr("size_unknown") if value is None else format_size(value)


def _totals(totals: ActionTotals) -> str:
    return tr("audit_history_totals", moved=format_count(totals.moved), size=format_size(totals.logical_moved),
              missing=format_count(totals.missing_sizes), deleted=format_count(totals.deleted),
              linked=format_count(totals.linked), compacted=format_count(totals.compacted),
              restored=format_count(totals.restored), failed=format_count(totals.failed),
              skipped=format_count(totals.skipped), unknown=format_count(totals.unknown))


def _batch(batch: BatchSummary) -> str:
    data = batch.observation
    if data is None:
        return ""
    moved = None if batch.totals.missing_sizes else batch.totals.logical_moved
    return batch_space(data, moved)


def _can_retry(event: OperationRecord) -> bool:
    return (event.retryable and event.outcome.status in ("failed", "skipped")
            and (event.reason == "manual" or event.reason.startswith("cleanup:"))
            and event.identity is not None and all(event.identity))


def retry_node(window: MainWindow, event: OperationRecord) -> Node | None:
    """Resolve against the current tree and policy. Historical paths never authorize a move."""
    root = window.results.tree_model.root
    panel = window.results.cleanup
    if (not _can_retry(event) or window._closing or window.operation_busy or window.removal_blocked
            or root is None or root.path is None or panel.busy or panel.proposal_summary is None):
        return None
    node = entry_at(root, event.source)
    if (node is None or node is root or node.path != event.source or node.is_link or node.error
            or not node.snapshot or unpack_snapshot(node.snapshot).identity != event.identity):
        return None
    if event.reason.startswith("cleanup:"):
        group = panel.reasons_for([node]).get(node)
        if group is None or event.reason != f"cleanup:{group.key}":
            return None
    return node


def dispatch_request(window: MainWindow, dialog: RecentActions) -> None:
    """Recheck after closing the modal, then enter the standard confirmation or the checked undo path."""
    if dialog.undo_request and window._undo.restore(dialog.undo_request):
        return
    if dialog.retry_request and (node := retry_node(window, dialog.retry_request)) is not None:
        window.move_to_trash([node])
    elif dialog.retry_request or dialog.undo_request:
        window.statusBar().showMessage(tr("audit_history_unavailable"), 8000)


def _record_text(key: str, original: str) -> str:
    try:
        return tr(key)
    except KeyError:
        return original  # Retained records can describe rules/reasons from a newer release.
