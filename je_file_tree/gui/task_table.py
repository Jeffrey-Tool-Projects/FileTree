"""The task center's list of every background task, with controls for the selected one."""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHeaderView, QLabel, QPushButton, QTableView, QVBoxLayout, QWidget,
)

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.task_registry import FINISHED, Priority, Task, TaskState
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.task_sources import TaskFeed, describe_estimate

_HEADERS = ("task_column_task", "task_column_state", "task_column_progress", "task_column_rate",
            "task_column_priority")
_PRIORITIES = (Priority.HIGH, Priority.NORMAL, Priority.LOW)
ModelIndex = QModelIndex | QPersistentModelIndex


def state_text(task: Task) -> str:
    """Translated state, with the waiting reason or the failure."""
    text = tr(f"task_state_{task.state.value}")
    if task.state == TaskState.WAITING and task.waiting:
        text += " · " + tr(task.waiting)
    if task.state in FINISHED and task.error:  # failed, partly done, stopped: say why and how many
        text += " · " + task.error
    return text


def progress_text(task: Task) -> str:
    """Done of total, in bytes or items; the percentage when the total is known."""
    def amount(value: int) -> str:
        return format_size(value) if task.unit == "bytes" else format_count(value)

    if task.total:
        return f"{amount(task.done)} / {amount(task.total)} ({min(100, task.done * 100 // task.total)}%)"
    return amount(task.done) if task.done else ""


def _cell(task: Task, column: int) -> str:
    match column:
        case 0:
            mark = " · " + tr("task_irreversible") if task.irreversible else ""
            merged = " · " + tr("task_merged", count=format_count(task.merged)) if task.merged else ""
            text = task.title + mark + merged
        case 1:
            text = state_text(task)
        case 2:
            text = progress_text(task)
        case 3:
            text = describe_estimate(task)
        case _:
            text = tr(f"task_priority_{task.priority.name.lower()}")
    return text


class TaskTableModel(QAbstractTableModel):
    """Rows are registry snapshots; ``reload`` replaces them without a reset when the rows stay the same."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tasks: list[Task] = []

    def reload(self, tasks: list[Task]) -> None:
        """Show ``tasks``; keep the view's selection when the same tasks are listed in the same order."""
        if [task.id for task in tasks] == [task.id for task in self.tasks]:
            self.tasks = tasks
            if tasks:
                self.dataChanged.emit(self.index(0, 0), self.index(len(tasks) - 1, len(_HEADERS) - 1))
            return
        self.beginResetModel()
        self.tasks = tasks
        self.endResetModel()

    def rowCount(self, parent: ModelIndex = QModelIndex()) -> int:  # noqa: B008
        """Qt: one row per task."""
        return 0 if parent.isValid() else len(self.tasks)

    def columnCount(self, parent: ModelIndex = QModelIndex()) -> int:  # noqa: B008
        """Qt: task, state, progress, rate and priority."""
        return 0 if parent.isValid() else len(_HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        """Qt: translated headings."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(_HEADERS[section]) if 0 <= section < len(_HEADERS) else None
        return None

    def data(self, index: ModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        """Qt: task text; the full target as tooltip."""
        if not index.isValid() or not 0 <= index.row() < len(self.tasks):
            return None
        task = self.tasks[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole:
            return "\n".join(filter(None, (task.title, task.target, state_text(task))))
        return _cell(task, index.column()) if role == Qt.ItemDataRole.DisplayRole else None


class TaskTable(QWidget):
    """The unified list plus pause, cancel, rerun, priority and stop-all for the selected task."""

    def __init__(self, feed: TaskFeed, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.feed = feed
        self.model = TaskTableModel(self)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setAccessibleName(tr("task_all"))
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.verticalHeader().hide()
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.view.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.view.setMinimumHeight(self.view.fontMetrics().lineSpacing() * 8)
        self.pause = QPushButton(tr("scan_pause"))
        self.cancel = QPushButton(tr("scan_stop"))
        self.rerun = QPushButton(tr("task_rerun"))
        self.priority = QComboBox()
        self.priority.setAccessibleName(tr("task_column_priority"))
        for priority in _PRIORITIES:
            self.priority.addItem(tr(f"task_priority_{priority.name.lower()}"), priority)
        self.stop_all = QPushButton(tr("task_stop_all"))
        self.report = QLabel()
        self.report.setWordWrap(True)
        self.pause.clicked.connect(lambda: self._request("pause"))
        self.cancel.clicked.connect(lambda: self._request("cancel"))
        self.rerun.clicked.connect(lambda: self._request("rerun"))
        self.priority.activated.connect(self._prioritize)
        self.stop_all.clicked.connect(self._stop_all)
        self.view.selectionModel().selectionChanged.connect(lambda *_: self._buttons())
        self._empty = EmptyHint(self.view, lambda: tr("task_none"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel(tr("task_all"))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        layout.addWidget(self.view, 1)
        actions = DialogRow(self.pause, self.cancel, self.rerun, self.priority, self.stop_all)
        actions.layout().addStretch(1)
        layout.addWidget(actions)
        layout.addWidget(self.report)
        self._buttons()

    def current(self) -> Task | None:
        """The selected task, if any."""
        rows = self.view.selectionModel().selectedRows()
        return self.model.tasks[rows[0].row()] if rows and rows[0].row() < len(self.model.tasks) else None

    def refresh(self) -> None:
        """Sample the window's workers and redraw, keeping the selected task selected."""
        selected = self.current()
        self.feed.sync()
        self.model.reload(self.feed.registry.snapshot())
        if selected is not None and self.current() is None:
            for row, task in enumerate(self.model.tasks):
                if task.id == selected.id:
                    self.view.selectRow(row)
                    break
        self._buttons()

    def _buttons(self) -> None:
        task = self.current()
        controls = self.feed.registry.controls(task.id) if task is not None else None
        live = task is not None and task.state not in FINISHED
        self.pause.setEnabled(live and controls.pause is not None and task.state != TaskState.STOPPING)
        self.pause.setText(tr("scan_resume" if live and task.state == TaskState.PAUSED else "scan_pause"))
        self.cancel.setEnabled(live and controls.cancel is not None and task.state != TaskState.STOPPING)
        self.rerun.setEnabled(task is not None and controls.rerun is not None
                              and (task.state in FINISHED or task.kind == "action_follow_changes"))
        self.priority.setEnabled(live)
        if task is not None:
            self.priority.setCurrentIndex(_PRIORITIES.index(task.priority))
        self.stop_all.setEnabled(bool(self.feed.registry.live()))

    def _request(self, action: str) -> None:
        task = self.current()
        if task is None:
            return
        if action == "rerun" and task.state not in FINISHED:
            controls = self.feed.registry.controls(task.id)
            if controls.rerun is not None:
                controls.rerun()
        else:
            self.feed.registry.request(task.id, action)
        self.refresh()

    def _prioritize(self) -> None:
        task = self.current()
        if task is not None:
            self.feed.registry.set_priority(task.id, self.priority.currentData())
            self.refresh()

    def _stop_all(self) -> None:
        report = self.feed.registry.stop_all()
        names = [task.title for task in self.feed.registry.snapshot() if task.id in report.unstoppable]
        text = tr("task_stopped", count=format_count(len(report.requested)))
        if names:
            text += "\n" + tr("task_unstoppable", names=", ".join(names))
        self.report.setText(text)
        self.refresh()
