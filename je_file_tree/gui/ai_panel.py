"""The AI tab: AI tool temporary folders, caches, local model stores and AI worktrees in the scan."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from je_file_tree.core.ai_usage import MODEL_KIND, TEMP_KIND, WORKTREE_KIND, AiEntry, ai_usage
from je_file_tree.core.formatting import format_count, format_size, format_time
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.cards import Tile
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.survey_panel import SurveyPanel, SurveyProxy
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.tree_model import NODE_ROLE

SIZE_COLUMN = 3


_MODEL_TINT, _REVIEW_TINT = semantic.DRIVE, semantic.CHANGE_UP


class AiModel(_TableModel[AiEntry]):
    """One row per recognised AI folder (temp/cache, model store or AI worktree)."""

    def build_columns(self) -> Sequence[Column[AiEntry]]:
        """Tool, kind, review status, size, allocated, modified and path."""
        return (
            Column("ai_tool", lambda row: row.tool, lambda row: row.tool.casefold()),
            Column("ai_kind", lambda row: tr("ai_kind_" + row.kind), lambda row: row.kind),
            Column("ai_status", self._status_text, self._status_rank),
            Column("column_size", lambda row: format_size(row.node.size, self.unit),
                   lambda row: row.node.size, numeric=True),
            Column("column_allocated", lambda row: format_size(row.node.allocated, self.unit),
                   lambda row: row.node.allocated, numeric=True),
            Column("column_modified", lambda row: format_time(row.node.modified), lambda row: row.node.modified),
            Column("column_path", lambda row: row.node.path or row.node.name,
                   lambda row: (row.node.path or row.node.name).casefold()),
        )

    def extra_data(self, row: AiEntry, role: int) -> Any:
        """Expose the recorded node for tree navigation and context menus."""
        if role == NODE_ROLE:
            return row.node
        return row.node.path or row.node.name if role == Qt.ItemDataRole.ToolTipRole else None

    def _status_text(self, row: AiEntry) -> str:
        if row.kind == MODEL_KIND:
            return tr("ai_status_model")
        return tr("ai_status_reviewable" if row.reviewable else "ai_status_recent")

    def tile(self, row: AiEntry) -> Tile:
        """The tool and what it keeps, its size and whether it is ready for review (amber) or a model store."""
        tint = _MODEL_TINT if row.kind == MODEL_KIND else _REVIEW_TINT if row.reviewable else None
        parts = (tr("ai_kind_" + row.kind), format_size(row.node.size, self.unit), self._status_text(row))
        return Tile("ai", QColor(tint) if tint else None, row.tool, " · ".join(parts))

    def _status_rank(self, row: AiEntry) -> int:
        if row.reviewable:
            return 0
        return 1 if row.kind != MODEL_KIND else 2


class _AiProxy(SurveyProxy):
    """Filter AI entries by kind and text (matching tool name or full path)."""

    def filterAcceptsRow(self, source_row: int, _source_parent: QModelIndex) -> bool:
        """Qt: keep rows matching both the kind chooser and the text filter."""
        model = self.sourceModel()
        row = model.row_at(source_row) if isinstance(model, AiModel) else None
        if row is None:
            return False
        if self._kind and row.kind != self._kind:
            return False
        if not self._text:
            return True
        path = (row.node.path or row.node.name).casefold()
        return self._text in row.tool.casefold() or self._text in path


class AiPanel(SurveyPanel):
    """Lazy sidebar view of AI temp/caches, model stores and AI worktrees in the current scan."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            AiModel(parent),
            _AiProxy(parent),
            ai_usage,
            sort_column=SIZE_COLUMN,
            column_widths=(155, 120, 125, 95, 95, 130, 360),
            parent=parent,
        )
        self.model.setParent(self)
        self.proxy.setParent(self)
        self.retranslate()

    def retranslate(self) -> None:
        """Re-read every translated text without rerunning the survey."""
        self._retranslate_common("ai_filter", "ai_review_stale", (
            ("", tr("ai_kind_all")),
            (TEMP_KIND, tr("ai_kind_temp")),
            (MODEL_KIND, tr("ai_kind_model")),
            (WORKTREE_KIND, tr("ai_kind_worktree")),
        ))
        self.review_button.setEnabled(
            self._summary is not None and self._summary.reviewable_count > 0 and self._current is None)
        self.status.setText(self._status_text())

    def _status_text(self) -> str:
        if self._current is not None:
            return tr("ai_reading")
        if (failure := self.failure_text()) is not None:
            return failure
        if self._root is None or self._summary is None:
            return tr("ai_hint")
        if not self._summary.count:
            return tr("ai_none")
        return tr(
            "ai_summary",
            count=format_count(self._summary.count),
            size=format_size(self._summary.total_size, self.model.unit),
            reviewable=format_count(self._summary.reviewable_count),
            reviewable_size=format_size(self._summary.reviewable_size, self.model.unit),
        )
