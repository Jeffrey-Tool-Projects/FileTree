"""Put a fresh listing of one scanned folder in place, keeping the subfolders it did not read again.

Follow changes learns which folders' own entries changed. Reading such a folder with
``ScanOptions(keep=kept_subfolders(folder))`` lists it again but leaves each subfolder it already holds
unread (marked ``KEPT``); ``refill`` then puts that listing into the same ``Node`` and hangs the kept
subfolders back, so a change directly in the scanned folder no longer reads the whole scan again.
A kept subfolder is matched by name and file identity, so one that was replaced is read instead.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping

from je_file_tree.core.node import Node
from je_file_tree.core.scanner import EXCLUDED, HIDDEN_OMITTED, KEPT, PARTIAL_FOLDER
from je_file_tree.core.snapshot import seconds, unpack_snapshot

_KEEPABLE = (None, PARTIAL_FOLDER, HIDDEN_OMITTED)  # read folders; one that failed or was stopped is read again


def kept_subfolders(folder: Node) -> frozenset[tuple[str, int, int]]:
    """``(name, device, file number)`` of the read subfolders directly in ``folder`` that a refresh may keep."""
    keep = set()
    for child in folder.children:
        if child.is_dir and not child.is_link and child.error in _KEEPABLE and child.snapshot is not None:
            device, number = unpack_snapshot(child.snapshot).identity
            if number:
                keep.add((child.name, device, number))
    return frozenset(keep)


def _identity(node: Node) -> tuple[int, int] | None:
    return None if node.snapshot is None else unpack_snapshot(node.snapshot).identity


def unchanged_listing(folder: Node, fresh: Node) -> bool:
    """Prove a shallow notification redundant without trusting just names, sizes or mtimes."""
    if (folder.error or fresh.error or not folder.snapshot or folder.snapshot != fresh.snapshot
            or len(folder.children) != len(fresh.children) or folder.owner != fresh.owner):
        return False
    children = {child.name: child for child in folder.children}
    for child in fresh.children:
        old = children.get(child.name)
        if old is None or old.error or child.is_link or old.is_link or old.is_dir != child.is_dir:
            return False
        if child.is_dir:
            if child.error != KEPT or not old.snapshot or old.snapshot != child.snapshot or old.owner != child.owner:
                return False
        elif (child.error or not old.snapshot or old.snapshot != child.snapshot
              or (old.size, old.allocated, old.modified, old.owner) !=
              (child.size, child.allocated, child.modified, child.owner)):
            return False
    return True


def refill(folder: Node, fresh: Node, *, above: bool = True) -> frozenset[str] | None:
    """Make ``folder`` hold ``fresh`` (a listing of it), correcting every total above it.

    ``folder`` keeps its identity, so the window's place in the tree and a root stay valid; its other
    old entries are detached. Returns the names of the subfolders kept, or None with nothing changed
    when a ``KEPT`` entry has no subfolder of the same name and identity left in ``folder``.
    Without ``above`` the folders above keep their old totals until ``add_up_above`` corrects them.
    """
    if not isinstance(folder.children, list) or not isinstance(fresh.children, list):
        return None
    known = {child.name: child for child in folder.children if child.is_dir and not child.is_link}
    swaps = []
    for index, child in enumerate(fresh.children):
        if child.error != KEPT:
            continue
        old = known.get(child.name)
        if old is None or _identity(old) is None or _identity(old) != _identity(child):
            return None
        swaps.append((index, old))
    children = fresh.children
    for index, old in swaps:
        entry = children[index]
        if old.snapshot != entry.snapshot:
            old.snapshot = entry.snapshot
            own_time = seconds(unpack_snapshot(entry.snapshot).modified_ns)
            old.modified = max([own_time, *(node.modified for node in old.children)])
        old.owner = entry.owner
        children[index] = old
    kept = {id(old) for _, old in swaps}
    for child in folder.children:
        if id(child) not in kept:
            child.parent = None
    for child in children:
        child.parent = folder
    before = folder.size, folder.allocated, folder.file_count, folder.dir_count
    own = (0.0 if folder.parent is None or fresh.snapshot is None
           else seconds(unpack_snapshot(fresh.snapshot).modified_ns))
    folder.children = children
    folder.snapshot, folder.error = fresh.snapshot, fresh.error
    _total(folder, own)
    if above:
        _correct_above(folder, before)
    return frozenset(old.name for _, old in swaps)


def _total(folder: Node, own: float) -> None:
    """Add up ``folder``'s direct entries the way the scanner does and sort them largest first."""
    children = folder.children
    folder.size = sum(child.size for child in children)
    folder.allocated = sum(child.allocated for child in children)
    folder.file_count = sum(child.file_count for child in children)
    folder.dir_count = sum(1 + child.dir_count for child in children
                           if child.is_dir and not child.is_link and child.error != EXCLUDED)
    folder.modified = max([own, *(child.modified for child in children)])
    if isinstance(children, list):
        children.sort(key=lambda child: (-child.size, child.name.lower()))


def _correct_above(folder: Node, before: tuple[int, int, int, int]) -> None:
    size, allocated = folder.size - before[0], folder.allocated - before[1]
    files, folders = folder.file_count - before[2], folder.dir_count - before[3]
    node = folder.parent
    while node is not None:
        node.size += size
        node.allocated += allocated
        node.file_count += files
        node.dir_count += folders
        own = (0.0 if node.parent is None or node.snapshot is None
               else seconds(unpack_snapshot(node.snapshot).modified_ns))
        node.modified = max(own, max((child.modified for child in node.children), default=0.0))
        node = node.parent


def add_up_above(folders: Iterable[Node]) -> None:
    """Total every folder above ``folders`` again, each once: for many refills at a time (``above=False``)."""
    waiting: dict[Node, int] = {}
    for folder in folders:
        chain = []
        node = folder.parent
        while node is not None and node not in waiting:
            chain.append(node)
            node = node.parent
        depth = -1 if node is None else waiting[node]
        for distance, above in enumerate(reversed(chain), 1):
            waiting[above] = depth + distance
    for node in sorted(waiting, key=waiting.__getitem__, reverse=True):
        own = (0.0 if node.parent is None or node.snapshot is None
               else seconds(unpack_snapshot(node.snapshot).modified_ns))
        _total(node, own)


def remaining_errors(errors: Iterable[tuple[str, str]], refilled: Mapping[str, frozenset[str]]
                     ) -> list[tuple[str, str]]:
    """``errors`` without those that refilling the folders ``refilled`` replaced (path -> subfolders kept)."""
    def replaced(path: str) -> bool:
        if path in refilled:
            return True
        while (above := os.path.dirname(path)) != path:
            kept = refilled.get(above)
            if kept is not None and os.path.basename(path) not in kept:
                return True
            path = above
        return False

    return [error for error in errors if not replaced(error[0])]


def refreshed_errors(errors: Iterable[tuple[str, str]], folder: str, kept: frozenset[str],
                     fresh: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """``errors`` without those a refill of ``folder`` replaced, plus the listing's own ``fresh`` ones.

    What was recorded inside a kept subfolder stays; ``folder`` itself and everything else in it was
    read again.
    """
    prefix = folder.rstrip("\\/") + os.sep

    def replaced(path: str) -> bool:
        if path == folder:
            return True
        return path.startswith(prefix) and path[len(prefix):].split(os.sep, 1)[0] not in kept

    return [error for error in errors if not replaced(error[0])] + list(fresh)
