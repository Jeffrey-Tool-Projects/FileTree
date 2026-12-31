"""Account for scan coverage without inferring emptiness from missing children."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import threading

from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way, paced_entries
from je_file_tree.core.scanner import EXCLUDED, HIDDEN_OMITTED, NOT_SCANNED


@dataclass(frozen=True, slots=True)
class Coverage:
    """Known logical bytes and folder counts; bytes in omitted branches are unknown, never zero."""

    known_bytes: int
    known_folders: int
    skipped_folders: int
    inaccessible_folders: int
    pending_folders: int
    unsafe: frozenset[Node]

    @property
    def complete(self) -> bool:
        """Whether every discovered branch and entry was read."""
        return not (self.unsafe or self.skipped_folders or self.inaccessible_folders or self.pending_folders)

    def can_clean(self, node: Node) -> bool:
        """Whether this snapshot contains complete coverage of the proposed entry."""
        return node.error is None and not node.is_link and node not in self.unsafe


def coverage_of(root: Node, *, cancel: threading.Event | None = None,
                entries: Callable[[Node], Sequence[Node]] | None = None) -> Coverage | None:
    """Survey omitted scopes and their ancestors; return None only when an explicit event cancels."""
    known = skipped = inaccessible = pending = 0
    folders: list[Node] = []
    unsafe: set[Node] = set()
    stack = [root]
    while stack:
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        folder = stack.pop()
        folders.append(folder)
        if folder.error in (EXCLUDED, HIDDEN_OMITTED):
            skipped += 1
        elif folder.error == NOT_SCANNED:
            pending += 1
        elif folder.error is not None:
            inaccessible += 1
        elif folder.name or folder.parent is not None:  # it has a path; building it cost 1.5 s per 20,000 folders
            known += 1
        children = folder.children if entries is None else entries(folder)
        has_gap = folder.error is not None
        for child in paced_entries(children, cancel):
            has_gap = has_gap or child.error is not None
            if child.is_dir and not child.is_link:
                stack.append(child)
        if has_gap:
            unsafe.add(folder)
    for folder in reversed(folders):
        if cancel is not None and cancel.is_set():
            return None
        if folder in unsafe and folder.parent is not None:
            unsafe.add(folder.parent)
    return Coverage(root.size, known, skipped, inaccessible, pending, frozenset(unsafe))
