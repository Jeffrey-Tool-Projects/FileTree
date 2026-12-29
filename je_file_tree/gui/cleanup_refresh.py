"""Carry cleanup state across filters and follow-changes updates without authorizing hidden rows."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple

from PySide6.QtCore import QItemSelection, QItemSelectionModel
from PySide6.QtWidgets import QTreeView

from je_file_tree.core.cleanup import CleanupGroup
from je_file_tree.core.node import Node
from je_file_tree.core.snapshot import NO_FILE_NUMBER, link_identity, stable_snapshot
from je_file_tree.gui.tree_model import NODE_ROLE


class _Identity(NamedTuple):
    path: str | None
    snapshot: bytes | Node
    size: int
    modified: float
    files: int
    folders: int


def _identity(node: Node) -> _Identity:
    # Freeze before refill detaches old names and mutates folder totals in place.
    snapshot = node.snapshot
    identity = stable_snapshot(snapshot) if snapshot and link_identity(snapshot)[1] != NO_FILE_NUMBER else node
    return _Identity(node.path, identity, node.size, node.modified, node.file_count, node.dir_count)


def selected_entries(view: QTreeView, groups: list[CleanupGroup]) -> list[Node]:
    """Read first-column ranges and checked tails in display order, skipping headers and stale entries.

    100k selected rows took 2.61 s via selectedRows() on Windows (2026-12-15).
    No Qt index per file is needed when a selection spans a contiguous group.
    """
    model = view.model()
    if not model.nodes_available:
        return []
    ranges: dict[int, list[tuple[int, int]]] = {}
    for span in view.selectionModel().selection():
        if not span.left():
            ranges.setdefault(span.parent().row(), []).append((span.top(), span.bottom() + 1))
    tail_nodes = getattr(model, "tail_nodes", None)
    tails = model.tails if tail_nodes is not None else set()
    nodes = []
    for row in sorted(ranges.keys() | tails):
        if not 0 <= row < len(groups):
            continue
        for first, end in sorted(ranges.get(row, ())):
            nodes.extend(groups[row].nodes[first:end])
        if row in tails:
            nodes.extend(tail_nodes(row))
    return nodes


def _load_for(model, row: int, runs: list[tuple[int, int]], current: int | None, count: int) -> None:
    """Expose what a restored selection needs; a checked run to the end may stay hidden as a checked tail."""
    expose = getattr(model, "expose", None)
    if expose is None:
        return
    shown = model.rowCount(model.index(row, 0))
    needed = current + 1 if current is not None else 0
    tail = bool(runs) and runs[-1][1] == count - 1
    if runs:
        first, end = runs[-1]
        needed = max(needed, (first if tail else end) + 1)
    if needed > shown:
        expose(row, needed)
        shown = model.rowCount(model.index(row, 0))
    if tail and shown < count:
        model.tails.add(row)


@dataclass(slots=True)
class CleanupSelection:
    """Qt owns visible checks. Only retain the filtered-out part between view changes."""

    hidden: set[Node] = field(default_factory=set)
    collapsed: set[str] = field(default_factory=set)


def _rules(groups: list[CleanupGroup], checked: set[Node]) -> dict[_Identity, str]:
    """A new rule matching the same entry must not inherit its old selection."""
    if not checked:
        return {}
    return {_identity(node): group.key for group in groups for node in group.nodes if node in checked}


class CleanupRefresh:
    """Filters keep exact node references. A live update also requires unchanged recorded metadata."""

    def __init__(self, view: QTreeView, groups: list[CleanupGroup], state: CleanupSelection,
                 deferred: set[Node] | None = None, available: list[CleanupGroup] | None = None):
        self.live = deferred is not None
        self.selected = state.hidden.union(selected_entries(view, groups))
        self.deferred = {_identity(node) for node in deferred or ()}
        self.rules = _rules(available or groups, self.selected) if self.live else {}
        current = view.currentIndex()
        self.current = None
        self.header = None
        if node := current.data(NODE_ROLE):
            self.current = self._key(node)
        elif current.isValid() and not current.parent().isValid():
            self.header = groups[current.row()].key
        self.scroll = view.verticalScrollBar().value()

    def _key(self, node: Node) -> Node | _Identity:
        return _identity(node) if self.live else node

    def selection_matches(self, view: QTreeView, groups: list[CleanupGroup], state: CleanupSelection,
                          available: list[CleanupGroup]) -> bool:
        """Permit a no-reset publication only when every check still identifies the same entry."""
        checked = state.hidden.union(selected_entries(view, groups))
        return self.selected == checked and self.rules == _rules(available, checked)

    def deferred_nodes(self, groups: list[CleanupGroup]) -> set[Node]:
        """Restore deferred status only for unchanged suggestions."""
        if not self.deferred:
            return set()
        return {node for group in groups for node in group.nodes if _identity(node) in self.deferred}

    def restore(self, view: QTreeView, groups: list[CleanupGroup], state: CleanupSelection,
                available: list[CleanupGroup]) -> None:
        """Intersect with the new candidates before partitioning visible and hidden checks."""
        if self.live and self.selected:
            self.selected = {node for group in available for node in group.nodes
                             if self.rules.get(_identity(node)) == group.key}
        model = view.model()
        selection = QItemSelection()
        flags = QItemSelectionModel.SelectionFlag
        for i, group in enumerate(groups):
            parent = model.index(i, 0)
            if group.key == self.header:
                view.selectionModel().setCurrentIndex(parent, flags.NoUpdate)
            if model.nodes_available and (self.selected or self.current):
                self._restore_group(view, group, parent, selection)
        state.hidden = self.selected
        view.selectionModel().select(selection, flags.ClearAndSelect)
        view.verticalScrollBar().setValue(self.scroll)

    def _restore_group(self, view, group, parent, selection):
        model = view.model()
        runs: list[tuple[int, int]] = []
        current = None
        start = None
        for row, node in enumerate(group.nodes):
            if self.current and self._key(node) == self.current:
                current = row
            if node in self.selected:
                self.selected.remove(node)
                if start is None:
                    start = row
            elif start is not None:
                runs.append((start, row - 1))
                start = None
        if start is not None:
            runs.append((start, len(group.nodes) - 1))
        _load_for(model, parent.row(), runs, current, len(group.nodes))
        if current is not None:
            # Qt scrolls to the current child on show, reopening a closed group.
            target = model.index(current, 0, parent) if model.initially_expanded(parent.row()) else parent
            view.selectionModel().setCurrentIndex(target, QItemSelectionModel.SelectionFlag.NoUpdate)
        last = model.columnCount() - 1
        shown = model.rowCount(parent)
        for first, end in runs:
            if first < shown:
                selection.select(model.index(first, 0, parent), model.index(min(end, shown - 1), last, parent))
