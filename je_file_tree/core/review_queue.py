"""Per-scan proposals. A review selection is never permission to perform a filesystem operation."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from je_file_tree.core.duplicates import DuplicateGroup
from je_file_tree.core.node import Node


class Source(StrEnum):
    CLEANUP = "smart_cleanup"
    MEDIA = "action_media_distribution"
    DUPLICATES = "tab_duplicates"
    RECLAIM = "reclaim_action"
    LEFTOVERS = "programs_page_leftovers"


@dataclass(slots=True)
class _Entry:
    path: str
    snapshot: bytes
    sources: set[Source]
    group: DuplicateGroup | None
    changed: bool = False


@dataclass(slots=True)
class ReviewPlan:
    sources: dict[Node, set[Source]]
    rejected: list[Node]


@dataclass(frozen=True, slots=True)
class QueueResult:
    """Outcome for each submitted occurrence, keeping refused nodes in request order."""

    added: int
    existing: int
    rejected: tuple[Node, ...]


def _ancestors(node: Node):
    parent = node.parent
    while parent is not None:
        yield parent
        parent = parent.parent


def _missing(nodes: Iterable[Node]) -> set[Node]:
    """Check each parent list once, including detached ancestors left with old parent pointers."""
    expected: dict[Node, set[Node]] = {}
    for candidate in nodes:
        node = candidate
        while (parent := node.parent) is not None:
            children = expected.setdefault(parent, set())
            if node in children:
                break
            children.add(node)
            node = parent
    missing = set()
    for parent, children in expected.items():
        children.difference_update(parent.children)
        missing.update(children)
    return missing


def _duplicate_members(groups: Sequence[DuplicateGroup]) -> dict[Node, DuplicateGroup | None]:
    """Map eligible extras to their evidence, keeping undecided groups and keepers blocked."""
    members = {}
    for group in groups:
        decided = group.kept in group.files
        for member in group.files:
            members[member] = group if decided and member is not group.kept and member not in members else None
    return members


class ReviewQueue:
    """Store original path, identity and provenance. Recheck against the current tree before review."""

    def __init__(self, root: Node) -> None:
        self.root = root
        self._entries: dict[Node, _Entry] = {}

    def __len__(self) -> int:
        return len(self._entries)

    def entries(self) -> list[tuple[Node, frozenset[Source], bool]]:
        """Queued entries in the order added: the entry, where it was added from, whether it changed since."""
        return [(node, frozenset(item.sources), item.changed) for node, item in self._entries.items()]

    def add(self, nodes: Iterable[Node], source: Source, groups: Sequence[DuplicateGroup] = ()) -> int:
        """Return the number refused. Keep distinct hard-link names for the savings calculation."""
        return len(self.add_with_result(nodes, source, groups).rejected)

    def add_with_result(self, nodes: Iterable[Node], source: Source,
                        groups: Sequence[DuplicateGroup] = ()) -> QueueResult:
        """Record the source on accepted proposals and report which choices need attention."""
        membership = _duplicate_members(groups)
        protected_folders = {parent for member in membership for parent in _ancestors(member)}
        physical = bool(self.root.path)
        added = existing = 0
        rejected = []
        for node in nodes:
            group = membership.get(node)
            if (not physical or node is self.root or node.snapshot is None or node.error or node.is_link
                    or not node.is_in(self.root) or not (path := node.path)
                    or source == Source.DUPLICATES and group is None
                    or node in membership and group is None or node in protected_folders):
                rejected.append(node)
                continue
            entry = self._entries.get(node)
            if entry is None:
                self._entries[node] = entry = _Entry(path, node.snapshot, set(), group)
                added += 1
            else:
                existing += 1
            entry.sources.add(source)
            if entry.group is None:
                entry.group = group
        return QueueResult(added, existing, tuple(rejected))

    def invalidate_branch(self, folder: Node) -> None:
        """A descendant refresh can expand an approved folder without changing its own snapshot."""
        current: Node | None = folder
        while current is not None:
            if (entry := self._entries.get(current)) is not None:
                entry.changed = True
            current = current.parent

    def remove(self, nodes: Iterable[Node]) -> None:
        """Drop a processed subtree, including any separately staged descendants."""
        removed = set(nodes)
        if not removed:
            return
        self._entries = {node: item for node, item in self._entries.items()
                         if node not in removed and removed.isdisjoint(_ancestors(node))}

    def discard_rejected(self, plan: ReviewPlan) -> None:
        """Forget only stale captures, keeping independently queued valid descendants."""
        for node in plan.rejected:
            self._entries.pop(node, None)

    def plan(self, groups: Sequence[DuplicateGroup] = (), *, cleanup: set[Node] | None = None) -> ReviewPlan:
        """Return only attached, unchanged entries. Preserve every source when collapsing descendants."""
        members = _duplicate_members(groups)
        blocked = {parent for node in members for parent in _ancestors(node) if parent in self._entries}
        missing = _missing(self._entries)
        accepted: dict[Node, set[Source]] = {}
        rejected = []
        for node, item in self._entries.items():
            group = members.get(node)
            if (item.changed or node in blocked or node in missing or not missing.isdisjoint(_ancestors(node))
                    or cleanup is not None and Source.CLEANUP in item.sources and node not in cleanup
                    or node.error or node.is_link or not node.is_in(self.root)
                    or node.snapshot != item.snapshot or node.path != item.path
                    or item.group is not None and item.group is not group
                    or node in members and group is None):
                rejected.append(node)
            else:
                accepted[node] = item.sources.copy()
        for node in rejected.copy():
            for parent in _ancestors(node):
                if parent in accepted:
                    del accepted[parent]
                    rejected.append(parent)
        sources = {}
        for node, origins in accepted.items():
            outer = node
            for parent in _ancestors(node):
                if parent in accepted:
                    outer = parent
            if outer is node:
                sources[node] = origins
            else:
                accepted[outer].update(origins)
        return ReviewPlan(sources, rejected)
