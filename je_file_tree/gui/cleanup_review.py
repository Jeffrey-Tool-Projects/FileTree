"""One explicit, editable review queue before clean-up confirmations."""

from __future__ import annotations

from collections.abc import Iterable
from sys import platform
import threading

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QThread, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QDialogButtonBox, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QTableView, QWidget,
)

from je_file_tree.core.formatting import format_count, format_size, format_time
from je_file_tree.core.cleanup import DETAILS, CleanupGroup, GroupReasons
from je_file_tree.core.node import Node, Outermost, outermost
from je_file_tree.core.review_queue import ReviewPlan
from je_file_tree.core.protected import REASONS, Protection, protection_of
from je_file_tree.core.savings import Savings, estimate_savings
from je_file_tree.gui import file_actions
from je_file_tree.gui.activity_row import ActivityRow
from je_file_tree.gui.dialog_cards import DialogRow, FixedRowCards, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.cleanup_text import explanation, source_information, title
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.table_selection import has_selected_rows, iter_selected_rows
from je_file_tree.gui.undo_worker import OFFER_SECONDS, undo_entry_limit
from je_file_tree.gui.worker_lifecycle import WorkerDialog
from je_file_tree.gui.window_fit import fit_window

_HEADERS = ("review_select", "column_path", "review_logical_size", "review_risk")
_MAX_ESTIMATES = 2  # one stale disk query may still be waiting for the OS


def _undo_hint(node: Node) -> str:
    limit = undo_entry_limit(platform)
    if limit is None:
        return tr("queue_undo_platform")
    if node.is_dir and 1 + node.file_count + node.dir_count > limit:
        return tr("queue_undo_limit", count=format_count(limit))
    return tr("queue_undo_check", seconds=str(OFFER_SECONDS))


class ReviewModel(QAbstractTableModel):
    """Lazy rows over the proposed outermost entries; only the checkbox column is editable."""

    selection_changed = Signal()

    def __init__(self, nodes: list[Node], reasons: dict[Node, str | CleanupGroup], places: list[Protection],
                 unit: str, parent: QWidget | None = None, *, precheck: bool = True) -> None:
        super().__init__(parent)
        self.nodes = outermost(nodes)
        self._reasons = reasons
        self.plan: ReviewPlan | None = None
        self._precheck = precheck
        self.checked = self._prechecked()
        self._places = places
        self._unit = unit

    def remove(self, nodes: Iterable[Node]) -> None:
        """Take ``nodes`` out of this review (and out of the checked ones) without touching any file."""
        gone = set(nodes)
        self.beginResetModel()
        self.nodes = [node for node in self.nodes if node not in gone]
        self.checked -= gone
        self.endResetModel()
        self.selection_changed.emit()

    def _prechecked(self) -> set[Node]:
        """Low-risk and unclassified entries, decided once per distinct reason instead of per row.

        500,000 rows of one low-risk rule (``tools/measure_cleanup_review``, Windows, 2026-12-17): building
        the review fell from 470 to 75 ms together with ``Outermost`` (U-20261217-60).
        """
        if not self._precheck:
            return set()
        verdicts: dict[int, bool] = {id(None): True}
        reasons = self._reasons
        distinct = reasons.groups if isinstance(reasons, GroupReasons) else (
            {id(value): value for value in reasons.values()}.values())
        for reason in distinct:
            details = reason.details if isinstance(reason, CleanupGroup) else DETAILS.get(reason)
            verdicts[id(reason)] = details is None or details.risk == "low"
        if all(verdicts.values()):
            return set(self.nodes)
        get = self._reasons.get
        return {node for node in self.nodes if verdicts[id(get(node))]}

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        """Qt: number of proposed paths."""
        return 0 if parent is not None and parent.isValid() else len(self.nodes)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        """Qt: review fields."""
        return 0 if parent is not None and parent.isValid() else len(_HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        """Qt: translated review headers."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(_HEADERS[section]) if 0 <= section < len(_HEADERS) else None
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        """Qt: only selection checkboxes can be edited."""
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return base | Qt.ItemFlag.ItemIsUserCheckable if index.isValid() and index.column() == 0 else base

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        """Qt: full paths and explanations are also available as tooltips."""
        if not index.isValid() or not 0 <= index.row() < len(self.nodes):
            return None
        node = self.nodes[index.row()]
        if role == Qt.ItemDataRole.AccessibleTextRole and index.column() == 0:
            return self.details_text(index.row())
        if role == Qt.ItemDataRole.CheckStateRole and index.column() == 0:
            return Qt.CheckState.Checked if node in self.checked else Qt.CheckState.Unchecked
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        if role == Qt.ItemDataRole.ToolTipRole:
            return self.details_text(index.row())
        return self._display(index.row(), index.column())

    def _display(self, row: int, column: int) -> str | None:
        match column:
            case 0:
                return ""
            case 1:
                return self.nodes[row].path
            case 2:
                return format_size(self.nodes[row].size, self._unit)
            case _:
                return self.risk_text(row)

    def risk_text(self, row: int) -> str:
        """Short risk and protected-path reason, independent of the current checkbox state."""
        node = self.nodes[row]
        _, details = self._rule(node)
        risk = tr("review_risk_low" if details is not None and details.risk == "low" else "review_risk_manual")
        if details and details.level == "confirm":
            risk = tr("cleanup_risk_confirm")
        protection = protection_of(node.path, self._places)
        return f"{risk}\n{tr(f'protected_{protection.reason}')}" if protection else risk

    def details_text(self, row: int) -> str:
        """Complete recorded metadata, evidence and consequences from the proposed entry."""
        node = self.nodes[row]
        key, details = self._rule(node)
        protection = protection_of(node.path, self._places)
        summary = tr(
            "review_details", path=node.path, rule=title(key) if key else tr("review_manual"),
            modified=format_time(node.modified), logical=format_size(node.size, self._unit),
            allocated=format_size(node.allocated, self._unit), risk=self.risk_text(row),
            protection=tr(f"protected_{protection.reason}") if protection else tr("review_not_protected"),
            consequence=explanation(key, details, node) if key is not None else tr("review_manual_reason"))
        if self.plan is not None:
            labels = " · ".join(tr(source.value).rstrip(".…") for source in sorted(self.plan.sources[node]))
            summary = "\n".join((tr("queue_sources", labels=labels), _undo_hint(node), summary))
        return f"{summary}\n{source_information(node, key)}" if key else summary

    def _rule(self, node: Node):
        reason = self._reasons.get(node)
        if isinstance(reason, CleanupGroup):
            return reason.key, reason.details
        return reason, DETAILS.get(reason)

    def setData(self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole) -> bool:
        """Qt: unchecking a row removes it from the eventual batch."""
        if not index.isValid() or index.column() != 0 or role != Qt.ItemDataRole.CheckStateRole:
            return False
        node = self.nodes[index.row()]
        checked = value in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
        if checked == (node in self.checked):
            return True
        if checked:
            self.checked.add(node)
        else:
            self.checked.discard(node)
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
        self.selection_changed.emit()
        return True

    def toggle_all(self) -> None:
        """Change the entire checkbox column with a single estimate request."""
        self._set_checks(set() if len(self.checked) == len(self.nodes) else set(self.nodes))

    def clear_checks(self) -> None:
        """Uncheck every entry, including a partial selection."""
        self._set_checks(set())

    def restore_checks(self) -> None:
        """Apply the opening review policy to the rows still in the list."""
        self._set_checks(self._prechecked())

    def _set_checks(self, checked: set[Node]) -> None:
        if checked == self.checked:
            return
        self.checked = checked
        self.dataChanged.emit(self.index(0, 0), self.index(len(self.nodes) - 1, 0), [Qt.ItemDataRole.CheckStateRole])
        self.selection_changed.emit()

    def selected_nodes(self) -> list[Node]:
        """Checked entries in the displayed order (a subset of outermost rows stays outermost)."""
        if not self.checked:
            return Outermost()
        if len(self.checked) == len(self.nodes):
            return Outermost(self.nodes)
        return Outermost(node for node in self.nodes if node in self.checked)


class _EstimateWorker(QThread):
    ready = Signal(object)

    def __init__(self, nodes: list[Node], root: Node, parent: QWidget) -> None:
        super().__init__(parent)
        self._nodes, self._root = nodes, root
        self._cancel = threading.Event()

    def stop(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        result = estimate_savings(self._nodes, root=self._root, cancel=self._cancel)
        if result is not None:
            self.ready.emit(result)


class CleanupReview(WorkerDialog):
    """Review every proposal and its consequences; accepting only returns a selection, never moves it."""

    def __init__(self, nodes: list[Node], reasons: dict[Node, str | CleanupGroup], places: list[Protection],
                 unit: str, root: Node, parent: QWidget | None = None, *, precheck: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("review_title"))
        fit_window(self, 980, 640)
        self.model = ReviewModel(nodes, reasons, places, unit, self, precheck=precheck)
        self._build_table()
        self.cards = FixedRowCards(self.view, "cleanup_review", "cleanup", (1,), (3,), (2,))
        self.cards.tiles.setAccessibleName(tr("review_title"))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self._build_inspection()
        self.scope = QLineEdit(root.path)
        self.scope.setReadOnly(True)
        self.scope.setAccessibleName(tr("review_scope"))
        self.scope.setToolTip(root.path)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("review_continue"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = dialog_body(self)
        self.hint = QLabel(tr("review_hint") if precheck else tr("cleanup_review_incomplete"))
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.select_all = QPushButton(tr("cleanup_select_all"))
        self.clear_checks = QPushButton(tr("review_deselect_all"))
        self.restore_checks = QPushButton(tr("review_reset_checks"))
        self.select_all.clicked.connect(self.model.toggle_all)
        self.clear_checks.clicked.connect(self.model.clear_checks)
        self.restore_checks.clicked.connect(self.model.restore_checks)
        actions = (self.select_all, self.clear_checks, self.restore_checks)
        for action in actions:
            action.setAutoDefault(False)
        layout.addWidget(DialogRow(*actions))
        self.restore_checks.setVisible(bool(self.model.checked))
        layout.addWidget(DialogRow(QLabel(tr("review_scope")), self.scope, stretch=1))
        layout.addWidget(self.cards, 1)
        layout.addWidget(self.activity)
        layout.addWidget(self.details)
        layout.addWidget(self.summary)
        layout.addWidget(DialogRow(DialogRow(self.open_folder, self._remove_rows), self.buttons, stretch=1))
        fields = (*actions, self.scope, *self.cards.buttons.values(), self.view, self.cards.tiles,
                  self.activity.button, self.details, self.open_folder, self._remove_rows)
        for before, after in zip(fields, fields[1:], strict=False):
            self.setTabOrder(before, after)
        self._root, self._unit = root, unit
        self._current: _EstimateWorker | None = None
        self._running: set[_EstimateWorker] = set()
        self.model.selection_changed.connect(self._estimate)
        if self.model.rowCount():
            self.view.setCurrentIndex(self.model.index(0, 0))
        self._estimate()

    def _build_inspection(self) -> None:
        self.activity = ActivityRow()
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                             Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.details.setTabChangesFocus(True)
        self.details.setAccessibleName(tr("review_details_label"))
        self.details.setMinimumHeight(100)
        self.details.setMaximumHeight(170)
        self.open_folder = QPushButton(tr("review_open_folder"))
        self.open_folder.setEnabled(False)
        self.open_folder.clicked.connect(self._open_folder)
        self._remove_rows = QPushButton(tr("queue_remove"))
        self._remove_rows.setAutoDefault(False)
        self._remove_rows.hide()
        self.view.selectionModel().currentChanged.connect(self._show_details)
        self.model.modelReset.connect(self._show_details)

    def show_queue(self, plan: ReviewPlan, remove) -> None:
        """Describe all sources and let the user discard checks without touching the files."""
        self.model.plan = plan
        self.setWindowTitle(tr("queue_open", count=format_count(self.model.rowCount())))
        self.hint.setText(tr("queue_hint"))
        self._show_details()
        # The highlighted rows, never the check marks: those mean "move" (UI review, U-20261219-09).
        self._remove_rows.show()
        self._remove_from_queue = remove
        self.view.selectionModel().selectionChanged.connect(self._queue_rows_changed)
        self._queue_rows_changed()  # a row may already be highlighted when the review opens
        self._remove_rows.clicked.connect(self._discard_rows)

    def _queue_rows_changed(self) -> None:
        self._remove_rows.setEnabled(has_selected_rows(self.view.selectionModel()))

    def _discard_rows(self) -> None:
        nodes = [self.model.nodes[row] for row in iter_selected_rows(self.view.selectionModel())]
        if not nodes:
            return
        self._remove_from_queue(nodes)
        self.model.remove(nodes)
        self.setWindowTitle(tr("queue_open", count=format_count(self.model.rowCount())))
        self._remove_rows.setEnabled(False)
        if not self.model.rowCount():
            self.reject()

    def _build_table(self) -> None:
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setTabKeyNavigation(False)
        self.view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header = self.view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        metrics = self.view.fontMetrics()
        risk = max((tr("review_risk_manual"), tr("cleanup_risk_confirm"),
                    *(tr(f"protected_{reason}") for reason in REASONS)),
                   key=metrics.horizontalAdvance)
        for column, sample in ((0, tr("review_select")), (2, tr("review_logical_size")), (3, risk)):
            self.view.setColumnWidth(column, min(260, max(100, metrics.horizontalAdvance(sample) + 24)))
        self.view.verticalHeader().setDefaultSectionSize(metrics.lineSpacing() * 3 + 8)

    def selected_nodes(self) -> list[Node]:
        """The final checked outermost entries."""
        return self.model.selected_nodes()

    def shutdown(self, *, wait: bool = True) -> None:
        """Stop estimate workers before closing or destroying the dialog."""
        self.activity.reset(wait=wait)
        self._estimate_pending = False
        self._current = None
        for worker in self._running.copy():
            worker.stop()
            if wait:
                wait_for(worker)

    def done(self, result: int) -> None:
        """Qt: cancellation and acceptance both end the estimate workers."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Keep Enter on the focused action even when Qt makes Continue the default button."""
        if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            super().keyPressEvent(event)
            return
        event.accept()
        focused = self.focusWidget()
        if isinstance(focused, QAbstractButton) and not event.isAutoRepeat():
            focused.click()

    def _open_folder(self) -> None:
        index = self.view.currentIndex()
        if index.isValid():
            file_actions.reveal_in_file_manager(self.model.nodes[index.row()].path)

    def _show_details(self) -> None:
        row = self.view.currentIndex().row()
        self.open_folder.setEnabled(row >= 0)
        if row < 0:
            self.activity.inspect()
            self.details.clear()
            return
        node = self.model.nodes[row]
        self.activity.inspect(node, self.model._rule(node)[0])
        self.details.setPlainText(self.model.details_text(row))

    def _estimate(self) -> None:
        self.estimate: Savings | None = None
        if self._current is not None:
            self._current.stop()
            self._current = None
        count, total = len(self.model.checked), self.model.rowCount()
        all_checked = count > 0 and count == total
        self.select_all.setEnabled(bool(total))
        self.select_all.setText(tr("review_deselect_all" if all_checked else "cleanup_select_all"))
        self.clear_checks.setVisible(0 < count < total)
        self.restore_checks.setEnabled(bool(total))
        # The estimate is advisory: a Continue that waited for it after every tick blocked large reviews
        # (UI plan #308). Accepted before it arrives, the move simply records no estimate.
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(count))
        self.summary.setToolTip("")
        self.summary.setText(tr("review_estimating", count=format_count(count)))
        self._estimate_pending = len(self._running) >= _MAX_ESTIMATES
        if not self._estimate_pending:
            self._start_estimate()

    def _start_estimate(self) -> None:
        self._estimate_pending = False
        worker = _EstimateWorker(self.selected_nodes(), self._root, self)
        self._current = worker
        self._running.add(worker)
        worker.ready.connect(lambda value: self._show_estimate(worker, value))
        worker.finished.connect(lambda: self._estimate_finished(worker))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _estimate_finished(self, worker: _EstimateWorker) -> None:
        self._running.discard(worker)
        if self._estimate_pending:
            self._start_estimate()

    def _show_estimate(self, worker: _EstimateWorker, value: Savings) -> None:
        if worker is not self._current:
            return
        self.estimate = value
        self._current = None
        recovery = (tr("size_unknown") if value.recoverable_max is None else
                    f"0–{format_size(value.recoverable_max, self._unit)}")
        free = tr("size_unknown") if value.free_now is None else format_size(value.free_now, self._unit)
        count = format_count(len(self.model.checked))
        logical = format_size(value.logical, self._unit)
        # One plain line first; the allocated, recoverable and free-space figures stay one hover away
        # (UI plan #308): the full sentence read as four competing numbers.
        self.summary.setText(tr("review_summary_plain", count=count, logical=logical, recoverable=recovery))
        self.summary.setToolTip(tr("review_summary", count=count, logical=logical,
                                   allocated=format_size(value.allocated, self._unit), recoverable=recovery, free=free))
        self._fit_summary()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.model.checked))

    def resizeEvent(self, event) -> None:
        """Qt: preserve every wrapped estimate line when the review width changes."""
        super().resizeEvent(event)
        self._fit_summary()

    def _fit_summary(self) -> None:
        self.summary.setMinimumHeight(max(self.summary.fontMetrics().height(),
                                          self.summary.heightForWidth(self.summary.width())))
        self.layout().activate()
