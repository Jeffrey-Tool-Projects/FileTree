"""Put back entries of the current user's bin that FileTree did not move there itself.

Undo knows an entry from before it was moved. Here the only witness is the bin: the receipt names the original
path, and the entry itself is captured as it lies there now. That capture is made before the user is asked, and
``windows_restore`` and ``trash_restore`` check all of it again before each restore, as they do for Undo: the
system's own record of the original path has to agree, nothing is overwritten and no payload is deleted.

What cannot go back is refused with its reason. A missing original folder is not created and no other place is
chosen; the system's own bin window can still restore such an item.
"""

from __future__ import annotations

import os
import re
import stat
import sys
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field

from je_file_tree.core.mounts import mount_points
from je_file_tree.core.no_replace import directory_stamps
from je_file_tree.core.snapshot import stable_snapshot, stat_snapshot
from je_file_tree.core.trash_items import TrashItem, read_receipt
from je_file_tree.core.trash_restore import RestorePlan, TrashOrigin, prepare_restore
from je_file_tree.core.windows_restore import WindowsRestorePlan, prepare_windows_restore

# The system's list is searched from its start for each item, once before the question and once to restore it:
# 0.77 ms for every item in the bin (measured 2026-12-23), so 100 items of a bin with 1,000 take about 77 s.
MAX_ITEMS = 100
NO_RECORD, UNUSABLE, OCCUPIED, PARENT_GONE, CHANGED, TWICE = (
    "no_record", "unusable", "occupied", "parent_gone", "changed", "twice")
REASONS = (NO_RECORD, UNUSABLE, OCCUPIED, PARENT_GONE, CHANGED, TWICE)
_LOCAL = re.compile(r"[A-Za-z]:\\[^:]+\Z")
_BIN = "$recycle.bin"


class PutBackRefusedError(ValueError):
    """An item cannot go back to where it came from; ``reason`` is one of ``REASONS``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(slots=True)
class PutBackCheck:
    """What a selection comes to: the captured plans to ask about, and what cannot go back."""

    ready: list[tuple[TrashItem, RestorePlan | WindowsRestorePlan]] = field(default_factory=list)
    refused: list[tuple[TrashItem, str]] = field(default_factory=list)  # one of ``REASONS`` or the system's words


def available() -> bool:
    """Whether this system keeps receipts that say where an item came from."""
    return sys.platform == "win32" or sys.platform.startswith("linux")


def original_path(item: TrashItem) -> str:
    """The exact place ``item`` goes back to.

    :raises PutBackRefusedError: without a receipt, or when its path is not a plain one on the bin's own drive
    """
    if not item.payload or not item.original:
        raise PutBackRefusedError(NO_RECORD)
    if sys.platform == "win32":
        path = item.original
        if (not _LOCAL.match(path) or os.path.abspath(path) != path or _BIN in path.casefold().split("\\")
                or os.path.splitdrive(path)[0].casefold() != os.path.splitdrive(item.payload)[0].casefold()):
            raise PutBackRefusedError(UNUSABLE)
        return path
    path = item.original if item.original.startswith("/") else os.path.join(_mount(item.payload), item.original)
    if os.path.normpath(path) != path or "\0" in path:
        raise PutBackRefusedError(UNUSABLE)
    return path


def prepare_put_back(item: TrashItem, *, cancel: threading.Event | None = None) -> RestorePlan | WindowsRestorePlan:
    """Capture ``item`` as it lies in the bin now, for a restore the user has yet to approve. Changes nothing.

    :raises PutBackRefusedError: when it cannot go back, with the reason
    :raises OSError, ValueError: when it cannot be read or is of a kind the restore refuses (linked, online only,
        more than 100,000 entries)
    """
    path = original_path(item)
    folder = os.path.dirname(path)
    if os.path.lexists(path):
        raise PutBackRefusedError(OCCUPIED)
    try:
        found = os.lstat(folder)
    except (FileNotFoundError, NotADirectoryError):
        raise PutBackRefusedError(PARENT_GONE) from None
    if stat.S_ISREG(found.st_mode):
        raise PutBackRefusedError(PARENT_GONE)
    try:
        origin = TrashOrigin(path, stable_snapshot(stat_snapshot(item.payload)), directory_stamps(folder))
        if sys.platform != "win32":
            return prepare_restore(origin, item.payload, _mount(item.payload), cancel=cancel)
        plan = prepare_windows_restore(origin, actual=item.payload, cancel=cancel)
        if read_receipt(item.payload) != item:
            raise PutBackRefusedError(CHANGED)
    except FileNotFoundError:
        raise PutBackRefusedError(CHANGED) from None
    return plan


def check_items(items: Sequence[TrashItem], *, cancel: threading.Event | None = None) -> PutBackCheck:
    """Capture every item of a selection, or note why it cannot go back. Stops early when canceled."""
    check, taken = PutBackCheck(), set()
    for item in items:
        if cancel is not None and cancel.is_set():
            break
        try:
            plan = prepare_put_back(item, cancel=cancel)
            place = os.path.normcase(plan.origin.path)
            if place in taken:
                raise PutBackRefusedError(TWICE)
        except (OSError, ValueError) as error:  # a refusal is a ValueError that carries its reason
            check.refused.append((item, error.reason if isinstance(error, PutBackRefusedError) else str(error)))
            continue
        taken.add(place)
        check.ready.append((item, plan))
    return check


def _mount(path: str) -> str:
    """The mounted volume that holds ``path``; ``prepare_restore`` checks it again."""
    return max((root for root in mount_points() if os.path.commonpath((path, root)) == root), key=len, default="/")
