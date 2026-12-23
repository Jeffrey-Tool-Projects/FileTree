"""What an NTFS change journal recorded since an earlier point; read-only, no rights needed.

``core/windows_watch.py`` follows a journal while a scan is on screen. This reads it once, for a result
saved in an earlier run (``core/last_result.py``). The volume is opened for ``FILE_TRAVERSE`` only and
read with ``FSCTL_READ_UNPRIVILEGED_USN_JOURNAL``, which an ordinary account may do: its records leave
out names, and the number of the folder holding the entry is all that is needed here.

A journal keeps only its latest records. Measured 2026-12-23 on a PC in use, with the usual 32 MiB
journals: 322,000 records on D: reached back 8.2 hours and 352,000 on C: 5.4 hours, read in 0.35 s each.
"""

from __future__ import annotations

import ctypes
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TypeVar

from je_file_tree.core.pacing import give_way

_UNPRIVILEGED = 0x903AB  # FSCTL_READ_UNPRIVILEGED_USN_JOURNAL
_TRAVERSE = 0x20
_CLOSED = 0x80000000
_CHUNK = 1 << 20
_HEAD = struct.Struct("<IH2xQQqqI")  # size, version, file, folder, position, time, reasons
_SMALLEST, _VERSION = 60, 2
_RELINKED = 0x10000  # USN_REASON_HARD_LINK_CHANGE
# A file kept open is recorded at its first change and again when it is closed. Records this far before the
# point are read too, so that files still open then are listed again; a normal journal is read whole.
_EARLIER = 64 << 20
# Windows drops the oldest records, 8 MiB at a time here, whenever the journal is full. Reading from its start takes
# about 0.3 s for 32 MiB, and a drop in that time refuses the next read: begin again at what is left.
_REMOVED, _TRIES = 1181, 4  # ERROR_JOURNAL_ENTRY_DELETED
_EPOCH, _TICKS = 11644473600, 10_000_000  # Windows file times count 100 ns from 1601
_Read = TypeVar("_Read")


class JournalGapError(ValueError):
    """The journal cannot tell what changed since the point: read everything again."""


@dataclass(frozen=True, slots=True)
class JournalPoint:
    """A place in one volume's journal: everything recorded from ``position`` on came later."""

    volume: str
    journal: int
    position: int


class _Journal:
    """One open, readable journal of the NTFS volume holding a path."""

    def __init__(self, path: str) -> None:
        from je_file_tree.core import windows_watch  # noqa: PLC0415 - native backend
        from je_file_tree.core.windows_trash import _volume  # noqa: PLC0415 - native backend

        _root, self.volume = _volume(path)
        self._kernel = windows_watch._apis()
        self._handle = self._kernel.CreateFileW("\\\\?\\Volume" + self.volume, _TRAVERSE, 7, None, 3, 0, None)
        if self._handle in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.identifier, self.first, self.end = windows_watch._journal(self._kernel, self._handle)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._kernel.CloseHandle(self._handle)

    def holds(self, point: JournalPoint) -> bool:
        """Whether everything recorded since ``point`` is still here."""
        return (point.volume == self.volume and point.journal == self.identifier
                and self.first <= point.position <= self.end)

    def records(self, start: int, cancel: threading.Event | None = None) -> Iterator[tuple[int, int, int, int, int]]:
        """``(file, folder, position, time, reasons)`` of every record from ``start`` to the end seen on opening."""
        output, length = ctypes.create_string_buffer(_CHUNK), ctypes.c_uint32()
        while start < self.end and not (cancel is not None and cancel.is_set()):
            give_way()
            request = struct.pack("<qIIQQQ", start, 0xFFFFFFFF, 0, 0, 0, self.identifier)
            if not self._kernel.DeviceIoControl(self._handle, _UNPRIVILEGED, request, len(request), output, _CHUNK,
                                                ctypes.byref(length), None):
                raise ctypes.WinError(ctypes.get_last_error())
            payload = output.raw[:length.value]
            if len(payload) < 8:  # noqa: PLR2004 - the next position, eight bytes
                raise JournalGapError("Incomplete change journal reply")
            following, = struct.unpack_from("<q", payload)
            yield from _parsed(payload)
            if following <= start:
                return
            start = following


def _parsed(payload: bytes) -> Iterator[tuple[int, int, int, int, int]]:
    offset, end = 8, len(payload)
    while offset < end:
        if end - offset < _SMALLEST:
            raise JournalGapError("Truncated change journal record")
        size, version, file, folder, position, stamp, reasons = _HEAD.unpack_from(payload, offset)
        if version != _VERSION or size < _SMALLEST or size % 8 or offset + size > end:
            raise JournalGapError("Unknown change journal record")
        yield file, folder, position, stamp, reasons
        offset += size


def _reading(path: str, read: Callable[[_Journal], _Read]) -> _Read:
    """``read`` with the journal opened, and again from the start when Windows dropped records it was about to read."""
    for _attempt in range(_TRIES):
        journal = _Journal(path)
        try:
            return read(journal)
        except OSError as error:
            if getattr(error, "winerror", None) != _REMOVED:
                raise
        finally:
            journal.close()
    raise JournalGapError("The change journal loses its records faster than they can be read")


def journal_point(path: str) -> JournalPoint | None:
    """Where the journal of the volume holding ``path`` stands now, or None without a readable one."""
    if sys.platform != "win32":
        return None
    try:
        journal = _Journal(path)
    except (OSError, ValueError):
        return None
    try:
        return JournalPoint(journal.volume, journal.identifier, journal.end)
    finally:
        journal.close()


def earlier_point(path: str, point: JournalPoint, seconds: float) -> JournalPoint | None:
    """The place ``seconds`` before now, no later than ``point``; None when the journal starts after it.

    A scan read from the file table on disk can miss what was written seconds before it began, so its
    result has to be followed from a little earlier.
    """
    wanted = int((time.time() - seconds + _EPOCH) * _TICKS)

    def find(journal: _Journal) -> JournalPoint | None:
        if not journal.holds(point):
            return None
        first = True
        for _file, _folder, position, stamp, _reasons in journal.records(journal.first):
            if stamp >= wanted or position >= point.position:
                return None if first else JournalPoint(point.volume, point.journal, min(position, point.position))
            first = False
        return point
    try:
        return _reading(path, find)
    except (OSError, ValueError):
        return None


def still_held(path: str, point: JournalPoint | None) -> bool:
    """Whether the journal still holds everything since ``point``."""
    if point is None or sys.platform != "win32":
        return False
    try:
        journal = _Journal(path)
    except (OSError, ValueError):
        return False
    try:
        return journal.holds(point)
    finally:
        journal.close()


@dataclass(frozen=True, slots=True)
class JournalChanges:
    """What was recorded since a point, by file number, and where to read on from.

    ``folders`` hold an entry that was made, changed, renamed or removed. ``entries`` are those entries.
    ``relinked`` are the files among them that gained or lost a name: such a record names the folder of
    that name, while a write is recorded under only one of a file's names, perhaps outside the scan
    (checked 2026-12-23 on made-up files). The caller finds the other names by the file's number.
    """

    folders: frozenset[int]
    entries: frozenset[int]
    relinked: frozenset[int]
    point: JournalPoint


def changes_since(path: str, point: JournalPoint, cancel: threading.Event | None = None) -> JournalChanges:
    """Everything the journal of the volume holding ``path`` recorded since ``point``.

    :raises JournalGapError: when the journal no longer reaches back, was replaced or cannot be followed
    :raises OSError: when Windows refuses the journal
    """
    def read(journal: _Journal) -> JournalChanges:
        if not journal.holds(point):
            raise JournalGapError("The change journal no longer reaches back to the saved result")
        return _read(journal, point, cancel)
    try:
        return _reading(path, read)
    except JournalGapError:
        raise
    except ValueError as error:
        raise JournalGapError(str(error)) from error


def _read(journal: _Journal, point: JournalPoint, cancel: threading.Event | None) -> JournalChanges:
    folders: set[int] = set()
    entries: set[int] = set()
    relinked: set[int] = set()
    still_open: dict[int, int] = {}
    for entry, folder, position, _stamp, reasons in journal.records(max(journal.first, point.position - _EARLIER),
                                                                    cancel):
        if reasons & _CLOSED:
            still_open.pop(entry, None)
        else:
            still_open[entry] = folder
        if position < point.position:
            continue
        folders.add(folder)
        entries.add(entry)
        if reasons & _RELINKED:
            relinked.add(entry)
    folders.update(still_open.values())
    entries.update(still_open)
    return JournalChanges(frozenset(folders), frozenset(entries), frozenset(relinked),
                          JournalPoint(point.volume, point.journal, journal.end))
