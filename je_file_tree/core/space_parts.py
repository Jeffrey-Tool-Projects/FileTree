"""A folder's space as a few parts: its largest direct entries, and everything else as one.

The parts feed the space strip (``gui/space_strip.py``). Only the folder's own entries are read, never the
tree below them: 0.8 ms for a folder of 10,000 entries and 59 ms for one of 200,000 (Windows, 2026-12-22),
so the strip keeps its parts until the folder's total or number of entries changes.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from operator import attrgetter

from je_file_tree.core.node import Node

MOST_PARTS = 5  # five names and "everything else" are what a strip of a window's width can label
SMALLEST_SHARE = .01  # an entry below this would be a sliver nobody can point at: it joins the rest


@dataclass(frozen=True, slots=True)
class SpacePart:
    """One part of a folder. ``node`` is None for the entries gathered as "everything else"."""

    node: Node | None
    size: int
    share: float
    count: int = 1  # how many direct entries the part stands for


def space_parts(root: Node | None, limit: int = MOST_PARTS) -> tuple[SpacePart, ...]:
    """The largest entries of ``root``, largest first, then the rest; empty without a size to divide.

    A folder that is still being scanned may list entries its own total does not include yet: the shares
    are then taken of the entries' sum, so the parts never add up to more than the whole.
    """
    if root is None or not root.children:
        return ()
    entries = tuple(root.children)  # a running scan appends to the list meanwhile
    largest = heapq.nlargest(limit, entries, key=attrgetter("size"))
    total = max(root.size, sum(node.size for node in largest))
    if total <= 0:
        return ()
    parts = [SpacePart(node, node.size, node.size / total) for node in largest
             if node.size / total >= SMALLEST_SHARE]
    rest = total - sum(part.size for part in parts)
    if rest > 0:
        parts.append(SpacePart(None, rest, rest / total, max(len(entries) - len(parts), 0)))
    return tuple(parts)


def part_of(root: Node | None, node: Node | None) -> Node | None:
    """The direct entry of ``root`` that ``node`` is, or lies in; None for ``root`` itself and strangers."""
    while node is not None and node.parent is not root:
        node = node.parent
    return node if root is not None else None
