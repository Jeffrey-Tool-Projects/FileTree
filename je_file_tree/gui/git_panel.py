"""The Git tab: repositories, stale/active linked worktrees and submodules recorded in the scan."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QPushButton, QWidget

from je_file_tree.core.formatting import format_count, format_size, format_time
from je_file_tree.core.git_usage import ACTIVE_WORKTREE, REPOSITORY, STALE_WORKTREE, SUBMODULE, GitEntry, git_usage
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.cards import Tile
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.survey_panel import SurveyPanel, SurveyProxy
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.tree_model import NODE_ROLE

SIZE_COLUMN = 2
_ALL_WORKTREES = "__worktrees__"


_GIT_TINT, _STALE_TINT = semantic.GIT, semantic.CHANGE_UP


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

    def tile(self, row: GitEntry) -> Tile:
        """The repository or worktree, its kind, its size and the size of its ``.git``; stale ones in amber."""
        parts = (tr("git_kind_" + row.kind), format_size(row.node.size, self.unit),
                 f".git {format_size(row.git_size, self.unit)}")
        return Tile("git", QColor(_STALE_TINT if row.kind == STALE_WORKTREE else _GIT_TINT), row.node.name,
                    " · ".join(parts))

    def _kind_rank(self, row: GitEntry) -> int:
        order = (STALE_WORKTREE, ACTIVE_WORKTREE, REPOSITORY, SUBMODULE)
        return order.index(row.kind) if row.kind in order else len(order)


class _GitProxy(SurveyProxy):
    """Filter Git entries by kind and name/path text."""

    def filterAcceptsRow(self, source_row: int, _source_parent: QModelIndex) -> bool:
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


class GitPanel(SurveyPanel):
    """Lazy sidebar view of Git repositories and linked worktrees in the current scan."""

    history_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        self.history_button = QPushButton()
        self.history_button.clicked.connect(self._open_history)
        super().__init__(
            GitModel(parent),
            _GitProxy(parent),
            git_usage,
            sort_column=SIZE_COLUMN,
            column_widths=(170, 150, 95, 95, 130, 360),
            extra_buttons=(self.history_button,),
            parent=parent,
        )
        self.model.setParent(self)
        self.proxy.setParent(self)
        self.view.selectionModel().currentChanged.connect(lambda *_args: self._update_buttons())
        self.retranslate()

    def retranslate(self) -> None:
        """Re-read every translated text without rerunning the survey."""
        self._retranslate_common("git_filter", "git_review_stale", (
            ("", tr("git_kind_all")),
            (STALE_WORKTREE, tr("git_kind_stale_worktree")),
            (_ALL_WORKTREES, tr("git_kind_all_worktrees")),
            (REPOSITORY, tr("git_kind_repository")),
            (SUBMODULE, tr("git_kind_submodule")),
        ))
        self.history_button.setText(tr("action_git_history"))
        self._update_buttons()
        self.status.setText(self._status_text())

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
        if (failure := self.failure_text()) is not None:
            return failure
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
