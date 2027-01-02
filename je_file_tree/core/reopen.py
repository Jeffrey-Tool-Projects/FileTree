"""Bring a saved scan up to date by reading only the folders that changed since it was taken.

``core/windows_journal.py`` names those folders from the NTFS change journal, ``scanner.list_folders``
lists them again and ``core/refresh.py`` puts the listings into the tree, which nothing else holds yet.
Anything that leaves a doubt gives up (``None``), and the caller scans the folder in full: a journal that
no longer reaches back, another volume, a folder that cannot be told apart, or so many changed folders
that a full scan is no slower.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, replace

from je_file_tree.core.hard_links import account_hard_links
from je_file_tree.core.last_result import Captured, LastResults, capture
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.refresh import add_up_above, kept_subfolders, refill, remaining_errors
from je_file_tree.core.scan_paths import read_path
from je_file_tree.core.scanner import (
    EXCLUDED, TABLE_READER, ScanCancelledError, ScanOptions, ScanResult, list_folders,
)
from je_file_tree.core.snapshot import (
    NO_FILE_NUMBER, allocation_identity, stat_snapshot, unpack_allocation, unpack_snapshot,
)
from je_file_tree.core.windows_journal import (
    JournalChanges, JournalGapError, JournalPoint, changes_since, earlier_point, journal_point, still_held,
)

# Reading more than one folder in this many again is no quicker than scanning them all.
_SHARE, _ALWAYS = 4, 2000
_PACE = 4096
MIN_SECONDS = 2.0  # a folder scanned faster than this is scanned again as quickly as its result is opened
# An earlier result that cannot be brought up to date is worth showing only while a scan takes this long.
SHOW_OLDER_SECONDS = 10.0
_TABLE_LAG = 60.0  # the file table on disk may be seconds behind: follow its scans from a minute earlier
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CaughtUp:
    """A saved scan brought up to date: the scan, where its journal was read to, and the folders read again."""

    result: ScanResult
    point: JournalPoint
    folders: int


def catch_up(result: ScanResult, point: JournalPoint, options: ScanOptions, *,
             cancel: threading.Event | None = None, pause: threading.Event | None = None) -> CaughtUp | None:
    """``result`` with every folder changed since ``point`` read again, or None when it must be scanned in full.

    The tree is changed in place, so after None it is no longer the saved one: drop it.

    :raises ScanCancelledError: when ``cancel`` is set
    """
    root = result.root
    try:
        if root.path is None or root.snapshot is None or not _same_folder(root):
            return None
        # What changes from here on is after ``changes.point``: a later catch-up reads it. One pass is
        # therefore enough, as one scan is, however busy the drive.
        changes = changes_since(root.path, point, cancel)
        _check(cancel)
        found = _touched(root, changes, cancel)
        if found is None:
            return None
        touched, total = found
        if len(touched) > max(_ALWAYS, total // _SHARE):
            return None
        if touched and not _read_again(result, touched, options, cancel, pause):
            return None
    except (JournalGapError, OSError):
        return None
    if result.hard_links is not None:
        result = replace(result, hard_links=account_hard_links(root, cancel=cancel))
        _check(cancel)
    return CaughtUp(result, changes.point, len(touched))


def _check(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise ScanCancelledError


def _same_folder(root: Node) -> bool:
    current = unpack_snapshot(stat_snapshot(read_path(root.path or "")))
    recorded = unpack_snapshot(root.snapshot or b"")
    return bool(current.is_dir and not current.is_link and current.inode and current.identity == recorded.identity)


def _touched(root: Node, changes: JournalChanges, cancel: threading.Event | None) -> tuple[set[Node], int] | None:
    """The scanned folders to list again and how many folders there are; None when one cannot be recognised."""
    device = unpack_snapshot(root.snapshot or b"").device
    # Compared as recorded, 16 little-endian bytes, which spares a conversion per entry.
    folders, entries, relinked = (frozenset(number.to_bytes(16, "little") for number in numbers)
                                  for numbers in (changes.folders, changes.entries, changes.relinked))
    touched: set[Node] = set()
    total = 0
    stack = [root]
    while stack:
        folder = stack.pop()
        total += 1
        if total % _PACE == 0:
            _check(cancel)
        give_way()
        if folder.snapshot is None:
            return None  # nothing to recognise its records by
        volume, number, _attributes, _links = allocation_identity(folder.snapshot)
        if volume != device or number == NO_FILE_NUMBER:
            return None
        if number in folders or number in entries:
            touched.add(folder)
        for child in folder.children:
            if child.is_dir:
                if not child.is_link and child.error != EXCLUDED:
                    stack.append(child)
            elif child.snapshot is not None:
                _volume, number, _attributes, links = unpack_allocation(child.snapshot)
                if number in entries and (links > 1 or number in relinked):
                    touched.add(folder)
    return touched, total


def _read_again(result: ScanResult, changed: set[Node], options: ScanOptions, cancel: threading.Event | None,
                pause: threading.Event | None) -> bool:
    root = result.root
    chosen = sorted(changed, key=lambda node: node.depth)
    wanted = [(node.path or "", kept_subfolders(node)) for node in chosen]
    listings, errors = list_folders(root, wanted, options, cancel, pause)
    refilled: dict[str, frozenset[str]] = {}
    done = []
    for node, (path, _keep), fresh in zip(chosen, wanted, listings, strict=True):
        if node is not root and not node.is_in(root):
            continue  # a folder above it was read whole or no longer holds it
        if fresh is None:
            if node.parent is None or node.parent not in changed:
                return False  # gone, though its folder shows no sign of it
            continue
        kept = refill(node, fresh, above=False)
        if kept is None:
            return False
        refilled[path] = kept
        done.append(node)
    add_up_above(done)
    result.errors[:] = [*remaining_errors(result.errors, refilled), *errors]
    return True


@dataclass(frozen=True, slots=True)
class Reopened:
    """A saved scan opened again: ``current`` when brought up to date, else as it was at ``saved``."""

    result: ScanResult
    saved: float
    current: bool
    folders: int = 0


class KeptScan:
    """What one scan does with saved results: open the last one, and keep its own. Used on a worker thread.

    ``scope`` names everything that decides what a scan of the folder holds (the choices, the rights of
    this copy), so a result taken otherwise is never shown in its place. With ``fresh`` nothing is
    opened: the user asked for the folder to be read again.
    """

    def __init__(self, store: LastResults, root: str, scope: str, options: ScanOptions, *, fresh: bool = False) -> None:
        self._store, self._root, self._scope, self._options, self._fresh = store, root, scope, options, fresh
        self._point: JournalPoint | None = None
        self._started = time.time()
        self._elapsed: float | None = None  # of the scan a reopened result goes back to

    def open(self, cancel: threading.Event | None = None, pause: threading.Event | None = None) -> Reopened | None:
        """The last result brought up to date; an older one while a long scan follows; else None.

        :raises ScanCancelledError: when ``cancel`` is set
        """
        head = None if self._fresh else self._store.head(self._root, self._scope)
        if head is None:
            return None
        reachable = still_held(self._root, head.point)
        if not reachable and head.elapsed < SHOW_OLDER_SECONDS:
            return None
        try:
            result = self._store.load(head, cancel)
            if reachable and head.point is not None:
                caught = catch_up(result, head.point, self._options, cancel=cancel, pause=pause)
                if caught is not None:
                    self._point, self._elapsed = caught.point, head.elapsed
                    return Reopened(caught.result, head.saved, True, caught.folders)
                if head.elapsed < SHOW_OLDER_SECONDS:
                    return None
                result = self._store.load(head, cancel)  # the other tree may be half updated
            return Reopened(result, head.saved, False) if _same_folder(result.root) else None
        except (OSError, ValueError) as error:
            _LOG.warning("A saved result could not be opened: %s", error)
            return None

    def begin(self) -> None:
        """A full scan starts: remember where the change journal stands, before the first folder is read."""
        self._started = time.time()
        self._point, self._elapsed = journal_point(self._root), None

    def keep(self, result: ScanResult, cancel: threading.Event | None = None) -> Captured | None:
        """Copy a complete result before the window gets it; ``publish`` writes the copy afterwards."""
        elapsed = result.elapsed if self._elapsed is None else self._elapsed
        if elapsed < MIN_SECONDS:
            return None
        return capture(result, self._scope, self._point, elapsed=elapsed, cancel=cancel)

    def publish(self, taken: Captured) -> None:
        """Write the copy; a result that cannot be kept is only logged, since the scan itself is complete."""
        try:
            if self._elapsed is None and taken.reader == TABLE_READER and taken.point is not None:
                taken.point = earlier_point(self._root, taken.point, time.time() - self._started + _TABLE_LAG)
            self._store.write(taken)
        except (OSError, ValueError) as error:
            _LOG.warning("The result could not be kept: %s", error)
