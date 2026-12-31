"""The selected project's largest recorded Git and generated locations."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QLabel, QWidget

from je_file_tree.core.formatting import format_byte_share, format_count, format_size
from je_file_tree.core.projects import Project, ProjectLocation
from je_file_tree.gui.delegates import PathTailDelegate, ShareBarDelegate
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.inventory_tables import InventoryDetails, PathTable
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE, SHARE_ROLE


def _kind(item: ProjectLocation) -> str:
    return tr({"git": "project_git_dir", "git_pointer": "project_git_pointer",
               "generated": "project_generated"}[item.kind])


class LocationModel(_TableModel[ProjectLocation]):
    """Disjoint contributions, each relative to the whole selected project."""

    total = 0

    def build_columns(self) -> Sequence[Column[ProjectLocation]]:
        """Show coverage and review status separately, including for Git pointer files."""
        return (
            Column("project_location", lambda item: item.node.path, lambda item: item.node.path,
                   tip=lambda item: item.node.path),
            Column("project_kind", _kind, _kind),
            Column("column_size", lambda item: format_size(item.node.size, self.unit),
                   lambda item: item.node.size, numeric=True),
            Column("project_location_share", lambda item: format_byte_share(item.node.size, self.total),
                   lambda item: item.node.size, numeric=True),
            Column("column_allocated", lambda item: format_size(item.node.allocated, self.unit),
                   lambda item: item.node.allocated, numeric=True),
            Column("project_location_review", lambda item: tr("project_eligible" if item.reviewable
                                                              else "project_inventory_only"),
                   lambda item: item.reviewable),
            Column("project_coverage", lambda item: tr("project_partial" if item.incomplete else "project_recorded"),
                   lambda item: item.incomplete),
        )

    def extra_data(self, row: ProjectLocation, role: int) -> Any:
        """Keep the original recorded node for tree navigation and copying."""
        if role == SHARE_ROLE:
            return row.node.size / self.total if self.total else 0.0
        return row.node if role == NODE_ROLE else None


class LocationPanel(InventoryDetails):
    """Read-only, sortable location preview with complete counts for the selected project."""

    def __init__(self, unit: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._project: Project | None = None
        self.summary = QLabel(tr("project_no_locations"))
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.model = LocationModel(self)
        self.model.unit = unit
        self.view = PathTable()
        self.view.setModel(self.model)
        self.view.setAccessibleName(tr("project_locations"))
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setWordWrap(False)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.view.verticalHeader().hide()
        self.view.setItemDelegateForColumn(0, PathTailDelegate(self.view))
        self.view.setItemDelegateForColumn(3, ShareBarDelegate(self.view))
        header = self.view.horizontalHeader()
        header.moveSection(5, 3)
        for column, width in enumerate((250, 136, 98, 103, 100, 134, 110)):
            self.view.setColumnWidth(column, max(text_scaled(width), header.sectionSizeHint(column)))
        install_copy(self.view)
        self.set_content(self.summary, self.view)

    def show_project(self, row: Project | None) -> None:
        """Rebuild only when the project changes, preserving selection across column changes."""
        if row is self._project:
            return
        self._project = row
        self.model.total = row.node.size if row else 0
        self.model.set_rows(row.locations if row else ())
        if not row or not row.locations:
            self.summary.setText(tr("project_no_locations"))
            return
        self.summary.setText(tr("project_locations_summary", shown=format_count(len(row.locations)),
                                count=format_count(row.location_count), eligible=format_count(row.reviewable.count),
                                size=format_size(row.reviewable.size, self.model.unit)))
