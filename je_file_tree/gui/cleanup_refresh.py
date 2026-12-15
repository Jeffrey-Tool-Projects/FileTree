"""Carry cleanup view state across a follow-changes update, never across replaced entries."""

from __future__ import annotations

from PySide6.QtCore import QItemSelection, QItemSelectionModel
from PySide6.QtWidgets import QTreeView

from je_file_tree.core.cleanup import CleanupGroup
from je_file_tree.core.node import Node
from je_file_tree.core.snapshot import stable_snapshot
from je_file_tree.gui.tree_model import NODE_ROLE


def _key(node: Node) -> tuple:
    # Capture before refill detaches old names and updates folder totals in place.
    identity = stable_snapshot(node.snapshot) if node.snapshot else node
    return node.path, identity, node.size, node.modified, node.file_count, node.dir_count


class CleanupRefresh:
    """Save only selected/deferred records and the view position before the tree changes."""

    def __init__(self, view: QTreeView, groups: list[CleanupGroup], deferred: set[Node]):
        self.selected = {_key(node) for index in view.selectionModel().selectedRows()
                         if (node := index.data(NODE_ROLE)) is not None}
        self.deferred = {_key(node) for node in deferred}
        self.collapsed = {g.key for i, g in enumerate(groups)
                          if view.isVisible() and not view.isExpanded(view.model().index(i, 0))}
        current = view.currentIndex()
        self.current = None
        self.header = None
        if node := current.data(NODE_ROLE):
            self.current = _key(node)
        elif current.isValid() and not current.parent().isValid():
            self.header = groups[current.row()].key
        self.scroll = view.verticalScrollBar().value()

    def selection_matches(self, view: QTreeView) -> bool:
        return self.selected == {_key(node) for index in view.selectionModel().selectedRows()
                                 if (node := index.data(NODE_ROLE)) is not None}

    def deferred_nodes(self, groups: list[CleanupGroup]) -> set[Node]:
        if not self.deferred:
            return set()
        return {node for group in groups for node in group.nodes if _key(node) in self.deferred}

    def restore(self, view: QTreeView, groups: list[CleanupGroup]) -> None:
        model = view.model()
        selection = QItemSelection()
        flags = QItemSelectionModel.SelectionFlag
        for i, group in enumerate(groups):
            parent = model.index(i, 0)
            if group.key in self.collapsed:
                view.collapse(parent)
            if group.key == self.header:
                view.selectionModel().setCurrentIndex(parent, flags.NoUpdate)
            if self.selected or self.current:
                self._restore_group(view, group, parent, selection)
        view.selectionModel().select(selection, flags.ClearAndSelect)
        view.verticalScrollBar().setValue(self.scroll)

    def _restore_group(self, view, group, parent, selection):
        last = view.model().columnCount() - 1
        start = None
        for row, node in enumerate(group.nodes):
            key = _key(node)
            if key == self.current:
                view.selectionModel().setCurrentIndex(view.model().index(row, 0, parent),
                                                      QItemSelectionModel.SelectionFlag.NoUpdate)
            if key in self.selected:
                if start is None:
                    start = row
            elif start is not None:
                selection.select(view.model().index(start, 0, parent), view.model().index(row - 1, last, parent))
                start = None
        if start is not None:
            selection.select(view.model().index(start, 0, parent),
                             view.model().index(len(group.nodes) - 1, last, parent))
