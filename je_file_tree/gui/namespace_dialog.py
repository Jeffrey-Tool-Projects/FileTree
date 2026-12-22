"""Every-pair namespace preview, explicit collision choices and cancel/join operation lifecycle."""

from collections.abc import Sequence
import os
import re

from PySide6.QtCore import QSignalBlocker, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
    QHeaderView, QLineEdit, QMessageBox, QSplitter, QPlainTextEdit, QPushButton, QTableView, QVBoxLayout, QWidget,
)

from je_file_tree.core.rename_template import RenameTemplate
from je_file_tree.rename_facts import media_facts
from je_file_tree.core.export import export_table_csv
from je_file_tree.core.formatting import format_count
from je_file_tree.core.namespace_moves import NamespaceItem, NamespacePlan, NamespaceResult
from je_file_tree.core.node import Node
from je_file_tree.gui.dialog_cards import stack_widgets
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.entry_move_prompt import name_answers
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.namespace_worker import NamespaceOperationWorker, NamespacePreviewWorker, NamespaceRequest
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.lazy_details import set_lazy_details
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.task_sources import track_for
from je_file_tree.gui.worker_lifecycle import WorkerDialog, queue_worker, retire_worker
from je_file_tree.gui.tables import SORT_ROLE, Column, _TableModel
from je_file_tree.gui.window_fit import fit_window


def namespace_reason(item: NamespaceItem) -> str:
    """Translate stable refusal keys; preserve literal bounded OS error details."""
    if item.create_group and not item.reason:
        return tr("batch_new_group")
    return item.detail if item.reason == "error" else tr("namespace_reason_" + (item.reason or "ready"))


# A rename pattern beyond {name} {stem} {ext} {n} needs a RenameTemplate (and may read media facts).
_EXTENDED = re.compile(r"\{(?!(?:name|stem|ext|n)\})")


class NamespaceModel(_TableModel[NamespaceItem]):
    """Read-only exact source/destination/status rows, with complete text available for copying."""

    def __init__(self, parent: QWidget) -> None:
        self.outcomes: dict[Node, str] | None = None
        super().__init__(parent)

    def publish_results(self, outcomes: dict[Node, str]) -> None:
        self.outcomes = outcomes
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 5), self.index(self.rowCount() - 1, 5))

    def _outcome(self, item: NamespaceItem) -> str:
        return "" if self.outcomes is None else self.outcomes.get(item.node, tr("batch_pending"))

    def build_columns(self) -> Sequence[Column[NamespaceItem]]:
        """Each displayed destination is the exact name execution may attempt."""
        return (
            Column("namespace_source_name", lambda item: os.path.basename(item.source),
                   lambda item: os.path.basename(item.source).lower()),
            Column("namespace_source", lambda item: item.source, lambda item: item.source.lower()),
            Column("namespace_destination_name", lambda item: os.path.basename(item.destination),
                   lambda item: os.path.basename(item.destination).lower()),
            Column("namespace_destination", lambda item: item.destination, lambda item: item.destination.lower()),
            Column("namespace_status", namespace_reason, namespace_reason),
            Column("batch_result", self._outcome, self._outcome),
        )

    def extra_data(self, row: NamespaceItem, role: int) -> str | None:
        """Keep paths and refusal reasons literal in tooltips."""
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{row.source}\n{row.destination}\n{namespace_reason(row)}\n{self._outcome(row)}".rstrip()
        return None


class NamespaceDialog(WorkerDialog):
    """Review batch paths, confirm eligible rows, freeze controls and join owned workers on close."""

    def __init__(self, root: Node, nodes: Sequence[Node], unit: str, parent: QWidget, *, rename: bool) -> None:
        super().__init__(parent)
        self.root, self.nodes, self.unit, self.rename = root, tuple(nodes), unit, rename
        self._closed = self._stopped = False
        self._reported = False
        self.worker: NamespacePreviewWorker | None = None
        self.operation: NamespaceOperationWorker | None = None
        self.plan: NamespacePlan | None = None
        self.changed = False
        self.setWindowTitle(tr("menu_rename" if rename else "menu_move_folder"))
        fit_window(self, 1140, 650)
        self._build_controls()
        self._build_table()
        layout = QVBoxLayout(self)
        layout.addWidget(self.hint)
        layout.addLayout(self.fields)
        stack_widgets(layout, (self.collision, self.preview_button, self.panes, self.status, self.output,
                               self.apply_button, self.stop_button, self.close_buttons), self.panes)
        self.queue_label = QLabel(tr("batch_selection_hint"))
        self.queue_label.setTextFormat(Qt.TextFormat.PlainText)
        self.queue_label.setWordWrap(True)
        layout.insertWidget(layout.indexOf(self.panes), self.queue_label)
        self._query()

    def _build_replacement(self) -> None:
        """Find and replace fields for the rename pattern (a bounded expression and literal text)."""
        self.find, self.replace = QLineEdit(), QLineEdit()
        for field, key in ((self.find, "namespace_find"), (self.replace, "namespace_replace")):
            field.setPlaceholderText(tr(key))
            field.setAccessibleName(tr(key))
            field.setToolTip(tr(key + "_tip"))
            field.setVisible(self.rename)
            field.textChanged.connect(self._invalidate)

    def _build_controls(self) -> None:
        self.hint = QLabel(tr("namespace_rename_hint" if self.rename else "namespace_move_hint"))
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        value = self.nodes[0].name if self.rename and len(self.nodes) == 1 else "{n}-{name}"
        self.destination = QLineEdit(value if self.rename else self.root.path)
        self.destination.setAccessibleName(tr("namespace_pattern" if self.rename else "namespace_destination"))
        self.destination.textChanged.connect(self._invalidate)
        self.browse = QPushButton(tr("menu_move_folder"))
        self.browse.clicked.connect(self._browse)
        self.browse.setVisible(not self.rename)
        self.destination.setToolTip(tr("namespace_tokens") if self.rename else "")
        self._build_replacement()
        self.fields = QHBoxLayout()
        self.fields.addWidget(self.destination, 1)
        self.fields.addWidget(self.find)
        self.fields.addWidget(self.replace)
        self.fields.addWidget(self.browse)
        self.group_by = QComboBox()
        for key in ("none", "year", "month", "extension", "type"):
            self.group_by.addItem(tr("batch_group_" + key), "" if key == "none" else key)
        self.group_by.currentIndexChanged.connect(self._invalidate)
        self.group_by.setVisible(not self.rename)
        self.fields.addWidget(self.group_by)
        self.collision = QComboBox()
        for value in ("skip", "rename"):
            self.collision.addItem(tr("namespace_collision_" + value), value)
        self.collision.currentIndexChanged.connect(self._invalidate)
        self.preview_button = QPushButton(tr("namespace_preview"))
        self.preview_button.clicked.connect(self._query)
        self.apply_button = QPushButton(tr("namespace_apply"))
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self._apply)
        self.stop_button = QPushButton(tr("action_stop"))
        self.stop_button.clicked.connect(self.stop)
        self.close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.close_buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("budget_close"))
        self.close_buttons.rejected.connect(self.reject)
        self.pause_button = self.close_buttons.addButton(tr("scan_pause"), QDialogButtonBox.ButtonRole.ActionRole)
        self.pause_button.setEnabled(False)
        self.pause_button.hide()
        self.pause_button.clicked.connect(self._toggle_pause)
        self.records: list[tuple[str, str, str]] = []
        self.save_results = self.close_buttons.addButton(tr("batch_export"), QDialogButtonBox.ButtonRole.ActionRole)
        self.save_results.hide()
        self.save_results.clicked.connect(self._export)
        self.status = QLabel(tr("namespace_reading"))
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(130)
        self.output.hide()

    def _build_table(self) -> None:
        self.model = NamespaceModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.panes = QSplitter(Qt.Orientation.Horizontal)
        self.panes.setChildrenCollapsible(False)
        self.view = self._pane("namespace_source", (0, 1))
        self.target_view = self._pane("namespace_destination", (2, 3, 4))
        self.target_view.setSelectionModel(self.view.selectionModel())
        self.panes.setSizes([420, 660])
        header = self.target_view.horizontalHeader()
        header.moveSection(header.visualIndex(3), 5)
        for view, peer in ((self.view, self.target_view), (self.target_view, self.view)):
            view.verticalScrollBar().valueChanged.connect(peer.verticalScrollBar().setValue)
            view.horizontalHeader().sortIndicatorChanged.connect(self._align_sort)
        self.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)

    def _pane(self, title: str, columns: tuple[int, ...]) -> QTableView:
        view = QTableView()
        self.panes.addWidget(view)
        view.setAccessibleName(tr(title))
        view.setModel(self.proxy)
        view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        view.setSortingEnabled(True)
        view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        view.setWordWrap(False)
        view.setAlternatingRowColors(True)
        for column, width in enumerate((150, 255, 150, 280, 160, 140)):
            view.setColumnWidth(column, text_scaled(width))
            view.setColumnHidden(column, column not in columns)
        header = view.horizontalHeader()
        header.setMinimumSectionSize(text_scaled(90))
        header.setSectionResizeMode(columns[1], QHeaderView.ResizeMode.Stretch)
        install_copy(view)
        return view

    def _align_sort(self, column: int, order: Qt.SortOrder) -> None:
        for view in (self.view, self.target_view):
            header = view.horizontalHeader()
            with QSignalBlocker(header):
                header.setSortIndicator(column, order)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("menu_move_folder"), self.destination.text())
        if path:
            self.destination.setText(path)

    def _invalidate(self, _value: object = None) -> None:
        if self.operation is not None:
            return
        if self.worker is not None:
            self.worker.cancel.set()
        self.plan = None
        self.model.set_rows([])
        self.apply_button.setEnabled(False)
        self.status.setText(tr("namespace_preview_needed"))

    def _query(self) -> None:
        if self._closed or self.operation is not None:
            return
        if self.worker is not None:
            self.worker.cancel.set()
            retire_worker(self.worker, self)
        self._stopped, self.plan = False, None
        self.model.set_rows([])
        self.output.hide()
        self.status.setText(tr("namespace_reading"))
        self.apply_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        value = self.destination.text()
        pattern: str | RenameTemplate | None = value if self.rename else None
        if self.rename and (self.find.text() or _EXTENDED.search(value)):
            try:
                pattern = RenameTemplate(value, self.find.text(), self.replace.text(), media_facts)
            except ValueError as error:
                self.stop_button.setEnabled(False)
                self._failed(str(error))
                return
        request = NamespaceRequest(self.root, self.nodes, None if self.rename else value,
                                   pattern, self.collision.currentData(), self.group_by.currentData())
        worker = self._preview_worker(request)
        self.worker = worker
        worker.ready.connect(lambda plan: self.worker is worker and self._show(plan))
        worker.failed.connect(lambda reason: self.worker is worker and not worker.cancel.is_set()
                              and self._failed(reason))
        worker.finished.connect(lambda: self.worker is worker and self.operation is None
                                and self.stop_button.setEnabled(False))
        queue_worker(worker, lambda: not self._closed and self.worker is worker and not worker.cancel.is_set(), self)

    def _show(self, plan: NamespacePlan) -> None:
        if self._closed or self._stopped or self.worker is None or self.worker.cancel.is_set():
            return
        self.plan = plan
        self.model.set_rows(plan.items)
        eligible = sum(not item.reason for item in plan.items)
        self.status.setText(tr("namespace_summary", total=format_count(len(plan.items)),
                               ready=format_count(eligible), skipped=format_count(len(plan.items) - eligible)))
        self.apply_button.setEnabled(bool(eligible))

    def _apply(self) -> None:
        plan = self.plan
        if self._closed or plan is None or self.operation is not None or self.worker.cancel.is_set():
            return
        eligible = [item for item in plan.items if not item.reason]
        if not eligible:
            return
        question = QMessageBox(QMessageBox.Icon.Question, self.windowTitle(), "",
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        question.setTextFormat(Qt.TextFormat.PlainText)
        question.setText(self._question_text(len(eligible), len(plan.items) - len(eligible)))
        set_lazy_details(question, lambda: "\n\n".join(f"{item.source}\n→ {item.destination}" for item in eligible))
        name_answers(question, tr("answer_apply_names"), reversible=False)
        if (question.exec() != QMessageBox.StandardButton.Yes or self.plan is not plan
                or self._closed or self.worker.cancel.is_set()):
            return
        self.changed = True
        worker = self._operation_worker(plan)
        self.operation = worker
        for control in (self.destination, self.browse, self.collision, self.group_by,
                        self.preview_button, self.apply_button):
            control.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.pause_button.show()
        self.pause_button.setEnabled(True)
        self._position = 0
        self._queue_status(0)
        worker.position.connect(self._queue_status)
        worker.progressed.connect(lambda done, total: not self._closed and self.status.setText(
            tr("namespace_progress", done=format_count(done), total=format_count(total))))
        worker.ready.connect(self._end_queue)
        worker.failed.connect(self._end_queue)
        worker.refreshing.connect(self._end_queue)
        worker.ready.connect(self._completed)
        worker.refreshing.connect(lambda path: not self._closed and self.status.setText(
            tr("namespace_refreshing", path=path)))
        worker.failed.connect(self._failed)
        worker.finished.connect(lambda: not self._closed and self.stop_button.setEnabled(False))
        track_for(self, worker, self.windowTitle() or tr("task_rename_move"), target=plan.root.path or "",
                  cancel=lambda: self.operation is worker and self.stop_button.isEnabled() and self.stop_button.click(),
                  pause=lambda: self.operation is worker and self._toggle_pause())
        queue_worker(worker, lambda: not self._closed and self.operation is worker
                     and self.plan is plan and not worker.cancel.is_set(), self)

    def _toggle_pause(self) -> None:
        worker = self.operation
        if self._closed or worker is None or worker.result is not None or worker.cancel.is_set():
            return
        worker.cancel.toggle()
        self.pause_button.setText(tr("scan_resume" if worker.cancel.paused else "scan_pause"))
        self._queue_status(self._position)

    def _queue_status(self, number: int) -> None:
        worker = self.operation
        if self._closed or worker is None or worker.cancel.is_set() or self._reported:
            return
        self._position = number
        state = "batch_waiting" if not number else "batch_running"
        if worker.cancel.paused:
            if not number:
                state = "batch_paused_waiting"
            else:
                state = "batch_paused" if worker.cancel.parked.is_set() else "batch_pausing"
        text = tr(state)
        if number:
            item = worker.plan.items[number - 1]
            text += f"  {number}/{len(worker.plan.items)}  {os.path.basename(item.source)}"
        self.queue_label.setText(text)

    def _end_queue(self) -> None:
        self.pause_button.setEnabled(False)
        self.pause_button.hide()
        self.stop_button.setEnabled(self.operation.isRunning() and not self.operation.cancel.is_set())
        self.queue_label.clear()
        self.queue_label.hide()

    def _preview_worker(self, request: NamespaceRequest) -> NamespacePreviewWorker:
        return NamespacePreviewWorker(request, self)

    def _operation_worker(self, plan: NamespacePlan) -> NamespaceOperationWorker:
        return NamespaceOperationWorker(plan, self)

    def _question_text(self, count: int, skipped: int) -> str:
        return tr("namespace_confirm", count=format_count(count), skipped=format_count(skipped))

    def _completed(self, result: NamespaceResult) -> None:
        if self._closed:
            return
        self._reported = True
        self.status.setText(tr("namespace_done", moved=format_count(len(result.moved)),
                               skipped=format_count(len(result.skipped)), failed=format_count(len(result.failed)))
                            + ("\n" + tr("scan_cancelled") if result.canceled else ""))
        lines = self._records(result.moved, result)
        lines += [f"{tr('batch_created')} {path}" for path in result.created]
        lines += [tr("namespace_refreshed", path=path, files=format_count(files), errors=format_count(errors))
                  for path, files, errors in self.operation.refreshed]
        lines += [tr("namespace_refresh_failed", path=path, reason=reason)
                  for path, reason in self.operation.refresh_errors]
        if lines:
            self.output.setPlainText("\n\n".join(lines))
            self.output.show()

    def _records(self, successful: Sequence[NamespaceItem], result) -> list[str]:
        outcomes = {item.node: tr("batch_success") for item in successful}
        outcomes.update((item.node, reason) for item, reason in result.failed)
        outcomes.update((item.node, namespace_reason(item)) for item, _ in result.skipped)
        self.records = [(item.source, item.destination, outcomes.get(item.node, tr("batch_pending")))
                        for item in self.operation.plan.items]
        self.model.publish_results(outcomes)
        self.target_view.showColumn(5)
        self.save_results.show()
        return [f"{source}\n→ {target}\n{status}" for source, target, status in self.records]

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("batch_export"), "FileTree-results.csv", tr("csv_filter"))
        if path:
            try:
                columns = [tr("namespace_" + key) for key in ("source", "destination", "status")]
                export_table_csv(columns, self.records, path)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, self.windowTitle(), tr("export_failed", reason=str(exc)))

    def _failed(self, reason: str) -> None:
        if not self._closed:
            self.status.setText(tr("namespace_failed", reason=reason))
            self._reported = self.operation is not None

    def stop(self) -> None:
        """Cancel the current preview or stop an operation between entries."""
        if self.operation is not None:
            self.operation.cancel.set()
            self.pause_button.setEnabled(False)
            self.queue_label.setText(tr("batch_stopping"))
            # Dispatch and stop both run on the GUI thread. A queued job has no finished signal.
            if not self._reported and not self.operation.isRunning() and not self.operation.isFinished():
                self.operation.discard()
        elif self.worker is not None:
            self._stopped = True
            self.worker.cancel.set()
            self.apply_button.setEnabled(False)
            self.status.setText(tr("scan_cancelled"))
        self.stop_button.setEnabled(False)

    def shutdown(self, *, wait: bool = True) -> None:
        """Join both owned workers before result-tree edits or dialog destruction."""
        self._closed = True
        for worker in (self.worker, self.operation):
            if worker is not None:
                worker.cancel.set()
                if wait:
                    wait_for(worker)

    def done(self, result: int) -> None:
        """Qt: closing requests cancellation and waits through the current native operation."""
        if self.defer_done(result):
            return
        self.shutdown()
        self._report_unseen()
        super().done(result)

    def _report_unseen(self) -> None:
        worker = self.operation
        if self._reported or worker is None:
            return
        lines = [f"{path}: {reason}" for path, reason in worker.refresh_errors]
        if worker.result is not None:
            lines += [f"{item.source}\n→ {item.destination}\n{reason}" for item, reason in worker.result.failed]
        if worker.error:
            lines.append(worker.error)
        if lines:
            self._reported = True
            report = QMessageBox(QMessageBox.Icon.Warning, self.windowTitle(), "",
                                 QMessageBox.StandardButton.Ok, self.parentWidget())
            report.setTextFormat(Qt.TextFormat.PlainText)
            report.setText(tr("namespace_closed_errors"))
            set_lazy_details(report, lambda: "\n\n".join(lines))
            report.exec()
