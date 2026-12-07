"""The Git tab: repositories, stale/active linked worktrees and submodules recorded in the scan."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QModelIndex, QSignalBlocker, QSortFilterProxyModel, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QTableView, QVBoxLayout,
    QWidget,
)

from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size, format_time
from je_file_tree.core.git_usage import (
    ACTIVE_WORKTREE, REPOSITORY, STALE_WORKTREE, SUBMODULE, GitEntry, GitSummary, git_usage,
)
from je_file_tree.core.node import Node
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import SORT_ROLE, Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE

SIZE_COLUMN = 2
_ALL_WORKTREES = "__worktrees__"


class GitModel(_TableModel[GitEntry]):
    """One row per Git repository, linked worktree or submodule."""

    def build_columns(self) -> Sequence[Column[GitEntry]]:
        """Name, kind, total size, .git size, modified and path."""
        return (
            Column("column_name", lambda row: row.node.name, lambda row: row.node.name.casefold()),
            Column("git_tab_kind", lambda row: tr("git_kind_" + row.kind), self._kind_rank),
            Column("column_size", lambda row: format_size(row.node.size, self.unit),
                   lambda row: row.node.size, numeric=True),
            Column("project_git", lambda row: format_size(row.git_size, self.unit),
                   lambda row: row.git_size, numeric=True),
            Column("column_modified", lambda row: format_time(row.node.modified), lambda row: row.node.modified),
            Column("column_path", lambda row: row.node.path or row.node.name,
                   lambda row: (row.node.path or row.node.name).casefold()),
        )

    def extra_data(self, row: GitEntry, role: int) -> Any:
        """Expose the recorded folder node for navigation and context menus."""
        if role == NODE_ROLE:
            return row.node
        return row.node.path or row.node.name if role == Qt.ItemDataRole.ToolTipRole else None

    def _kind_rank(self, row: GitEntry) -> int:
        order = (STALE_WORKTREE, ACTIVE_WORKTREE, REPOSITORY, SUBMODULE)
        return order.index(row.kind) if row.kind in order else len(order)


class _GitProxy(QSortFilterProxyModel):
    """Filter Git entries by kind and name/path text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = ""
        self._text = ""

    def set_kind(self, kind: str) -> None:
        """Restrict to one Git kind (or all worktrees, or all entries when empty)."""
        if kind != self._kind:
            self._kind = kind
            self.invalidate()

    def set_text(self, text: str) -> None:
        """Case-insensitive substring filter over folder name and path."""
        folded = text.strip().casefold()
        if folded != self._text:
            self._text = folded
            self.invalidate()

    def filterAcceptsRow(self, source_row: int, _source_parent: QModelIndex) -> bool:  # noqa: N802 - Qt's name
        """Qt: keep rows matching both the kind chooser and text filter."""
        model = self.sourceModel()
        row = model.row_at(source_row) if isinstance(model, GitModel) else None
        if row is None:
            return False
        if self._kind == _ALL_WORKTREES:
            if row.kind not in (STALE_WORKTREE, ACTIVE_WORKTREE):
                return False
        elif self._kind and row.kind != self._kind:
            return False
        if not self._text:
            return True
        path = (row.node.path or row.node.name).casefold()
        return self._text in path


class GitWorker(QThread):
    """Survey recorded Git repos and worktrees off the GUI thread (zero disk I/O)."""

    ready = Signal(object)

    def __init__(self, root: Node, policy: CleanupPolicy, partial: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self.root, self.policy, self.partial = root, policy, partial
        self.cancel = threading.Event()

    def run(self) -> None:
        """Emit only a complete, uncanceled summary."""
        result = git_usage(self.root, policy=self.policy, partial=self.partial, cancel=self.cancel)
        if result is not None and not self.cancel.is_set():
            self.ready.emit(result)


class GitPanel(QWidget):
    """Lazy sidebar view of Git repositories and linked worktrees in the current scan."""

    selected = Signal(object)
    review_requested = Signal(object)
    policy_requested = Signal()
    history_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = GitModel(self)
        self.proxy = _GitProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.view = self._build_view()
        self.kind_filter = QComboBox()
        self.kind_filter.currentIndexChanged.connect(self._kind_changed)
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.proxy.set_text)
        self.review_button, self.history_button, self.policy_button = QPushButton(), QPushButton(), QPushButton()
        self.review_button.clicked.connect(self.review_stale)
        self.history_button.clicked.connect(self._open_history)
        self.policy_button.clicked.connect(self.policy_requested)
        self.view.selectionModel().currentChanged.connect(lambda *_args: self._update_buttons())
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar = QHBoxLayout()
        bar.addWidget(self.kind_filter)
        bar.addWidget(self.filter, 1)
        for button in (self.review_button, self.history_button, self.policy_button):
            bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.status)
        layout.addWidget(self.view, 1)
        self._root: Node | None = None
        self._policy = CleanupPolicy()
        self._partial = self._active = self._stale = False
        self._summary: GitSummary | None = None
        self._current: GitWorker | None = None
        self._running: set[GitWorker] = set()
        self.retranslate()

    def _build_view(self) -> QTableView:
        view = QTableView()
        view.setModel(self.proxy)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSortingEnabled(True)
        view.sortByColumn(SIZE_COLUMN, Qt.SortOrder.DescendingOrder)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.doubleClicked.connect(self._activate)
        for column, width in enumerate((170, 150, 95, 95, 130, 360)):
            view.setColumnWidth(column, text_scaled(width))
        install_copy(view)
        return view

    @property
    def busy(self) -> bool:
        """Whether a survey is currently running."""
        return self._current is not None

    def set_root(self, root: Node | None, *, partial: bool = False) -> None:
        """Attach a new scan root; surveys only when the tab is shown."""
        self._root, self._partial = root, partial
        self.refresh()

    def set_policy(self, policy: CleanupPolicy) -> None:
        """Apply updated clean-up policy ages/exclusions to stale worktree detection."""
        self._policy = policy
        self.refresh()

    def set_active(self, active: bool) -> None:
        """Run the survey on first showing; do nothing while hidden."""
        self._active = active
        if active and self._stale:
            self._start()

    def refresh(self) -> None:
        """Mark results stale and re-survey immediately only when visible."""
        self.stop()
        self._summary = None
        self.model.set_rows([])
        self._stale = True
        if self._active:
            self._start()
        else:
            self.retranslate()

    def stop(self, *, wait: bool = False) -> None:
        """Cancel running surveys; with ``wait``, join their threads before close."""
        self._current = None
        for worker in self._running.copy():
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def set_unit(self, unit: str = AUTO_UNIT) -> None:
        """Display sizes in ``unit``."""
        self.model.unit = unit
        self.model.refresh()
        self.retranslate()

    def review_stale(self) -> None:
        """Send policy-eligible stale Git worktrees to the central review queue."""
        if self._summary is None or self._current is not None:
            return
        nodes = [entry.node for entry in self._summary.rows if entry.reviewable]
        if nodes:
            self.review_requested.emit(nodes)

    def retranslate(self) -> None:
        """Re-read every translated text without rerunning the survey."""
        self.model.refresh()
        self._fill_kinds()
        self.filter.setPlaceholderText(tr("git_filter"))
        self.review_button.setText(tr("git_review_stale"))
        self.history_button.setText(tr("action_git_history"))
        self.policy_button.setText(tr("action_cleanup_policy"))
        self.policy_button.setToolTip(tr("action_cleanup_policy_tip"))
        self._update_buttons()
        self.status.setText(self._status_text())

    def _fill_kinds(self) -> None:
        wanted = self.kind_filter.currentData() or ""
        items = (
            ("", tr("git_kind_all")),
            (STALE_WORKTREE, tr("git_kind_stale_worktree")),
            (_ALL_WORKTREES, tr("git_kind_all_worktrees")),
            (REPOSITORY, tr("git_kind_repository")),
            (SUBMODULE, tr("git_kind_submodule")),
        )
        with QSignalBlocker(self.kind_filter):
            self.kind_filter.clear()
            for key, label in items:
                self.kind_filter.addItem(label, key)
            index = self.kind_filter.findData(wanted)
            self.kind_filter.setCurrentIndex(index if index >= 0 else 0)

    def _kind_changed(self, index: int) -> None:
        kind = self.kind_filter.itemData(index)
        self.proxy.set_kind(kind if isinstance(kind, str) else "")

    def _chosen(self) -> GitEntry | None:
        index = self.view.currentIndex()
        return self.model.row_at(self.proxy.mapToSource(index).row()) if index.isValid() else None

    def _update_buttons(self) -> None:
        reviewable = (self._summary is not None and any(entry.reviewable for entry in self._summary.rows)
                      and self._current is None)
        self.review_button.setEnabled(reviewable)
        chosen = self._chosen()
        self.history_button.setEnabled(chosen is not None and chosen.node.path is not None)

    def _open_history(self) -> None:
        chosen = self._chosen()
        if chosen is not None and chosen.node.path is not None:
            self.history_requested.emit(chosen.node)

    def _status_text(self) -> str:
        if self._current is not None:
            return tr("git_tab_reading")
        if self._root is None or self._summary is None:
            return tr("git_tab_hint")
        if not self._summary.count:
            return tr("git_none")
        return tr(
            "git_tab_summary",
            count=format_count(self._summary.count),
            worktrees=format_count(self._summary.worktree_count),
            stale=format_count(self._summary.stale_count),
            stale_size=format_size(self._summary.stale_size, self.model.unit),
        )

    def _start(self) -> None:
        self._stale = False
        if self._root is None:
            self.retranslate()
            return
        worker = GitWorker(self._root, self._policy, self._partial, self)
        self._current = worker
        self._running.add(worker)
        worker.ready.connect(lambda summary: self._show(worker, summary))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()
        self.retranslate()

    def _show(self, worker: GitWorker, summary: GitSummary) -> None:
        if worker is not self._current or worker.cancel.is_set():
            return
        self._current = None
        self._summary = summary
        self.model.set_rows(summary.rows)
        self.retranslate()

    def _finished(self, worker: GitWorker) -> None:
        self._running.discard(worker)
        if worker is self._current:
            self._current = None
        worker.deleteLater()
        self.retranslate()

    def _activate(self, index: QModelIndex) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.selected.emit(node)
