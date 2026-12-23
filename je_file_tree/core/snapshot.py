"""Compact no-follow filesystem snapshots for revalidating a later approved operation."""

from __future__ import annotations

import os
import math
import stat
import struct
import sys
from dataclasses import dataclass, replace
from types import SimpleNamespace
from typing import cast

_FORMAT = struct.Struct("<Q16sq16s16sIII")
_TIMES = struct.Struct("<dd")
_CHANGE_START = struct.calcsize("<Q16sq16s")
_CHANGE_END = _CHANGE_START + struct.calcsize("<16s")
_IDENTITY = struct.Struct("<Q16s48xI")  # the first two fields and the last one of ``_FORMAT``
_ALLOCATION = struct.Struct("<Q16s44xII")  # device, file number, attributes and link count
NO_FILE_NUMBER = bytes(16)
_LINK_TAGS = frozenset({0xA0000003, 0xA000000C})
_LINK_FLAG = 0x10000
RECALL_ON_OPEN = 0x40000
_ELSEWHERE = RECALL_ON_OPEN | 0x400000 | 0x1000  # recall on open, recall on data access, offline
# The file table's own index flags. Measured 2026-11-15 on Windows 11 (Python 3.14): ``os.lstat`` reports
# 0x10000010 on a new empty folder until something lists it, then 0x10, so an operation refused a folder
# scanned just before as changed. They never describe the entry and are cleared from every record.
INDEX_FLAGS = 0x10000000 | 0x20000000
_NORMAL = 0x80
_ARCHIVE = 0x20
# A Windows folder's own "size" is the size of NTFS's name index. A folder listing reports the copy kept in the
# parent's index, which NTFS leaves stale: measured 2026-12-18 on D: (1,613,612 entries), 29 folders listed as
# 0 bytes while os.lstat and the file table said 64 KiB to 2.5 MiB, and an operation then refused them as
# changed (progress.md #142). It never describes the folder's contents (an added or removed entry changes its
# times), so it is left out of every comparison on Windows.
_SIZE_FIELD = slice(struct.calcsize("<Q16s"), struct.calcsize("<Q16sq"))
_MODE_FIELD = slice(struct.calcsize("<Q16sq16s16s"), struct.calcsize("<Q16sq16s16sI"))
_NO_SIZE = bytes(_SIZE_FIELD.stop - _SIZE_FIELD.start)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Identity and metadata of the entry itself, never of a symlink/junction target."""

    device: int
    inode: int
    size: int
    modified_ns: int
    changed_ns: int
    mode: int
    attributes: int
    links: int

    @property
    def is_link(self) -> bool:
        """Whether the entry is a symlink or Windows junction."""
        return bool(self.mode & _LINK_FLAG)

    @property
    def is_dir(self) -> bool:
        """Whether this entry is a directory (possibly a junction)."""
        return stat.S_ISDIR(self.mode & ~_LINK_FLAG)

    @property
    def stored_here(self) -> bool:
        """Whether reading the file downloads nothing, as far as its attributes tell."""
        return not self.attributes & _ELSEWHERE

    @property
    def identity(self) -> tuple[int, int]:
        """Device and file number; a zero file number denotes unavailable identity."""
        return self.device, self.inode


def pack_snapshot(info: os.stat_result, *, file_times: bool = False) -> bytes:
    """Pack metadata; optionally retain file atime/birthtime from the same stat, without another call.

    Times add 16 bytes only to regular-file snapshots (100k-entry measurement: +16 versus +64
    bytes for two float fields, measured 2026-10-07). Directory/link times remain unavailable.
    POSIX ctime is metadata-change time, never used as creation time.
    """
    link = stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) in _LINK_TAGS
    mode = stat.S_IFMT(info.st_mode) | (_LINK_FLAG if link else 0)
    packed = _FORMAT.pack(info.st_dev, info.st_ino.to_bytes(16, "little"), info.st_size,
                        info.st_mtime_ns.to_bytes(16, "little", signed=True),
                        info.st_ctime_ns.to_bytes(16, "little", signed=True), mode,
                        getattr(info, "st_file_attributes", 0), info.st_nlink)
    if file_times and stat.S_ISREG(info.st_mode) and not link:
        birth = getattr(info, "st_birthtime", info.st_ctime if sys.platform == "win32" else 0.0)
        packed += _TIMES.pack(info.st_atime, birth)
    return packed


def unpack_snapshot(data: bytes) -> Snapshot:
    """Decode a snapshot only when its fields are needed."""
    if len(data) not in (_FORMAT.size, _FORMAT.size + _TIMES.size):
        raise ValueError("Invalid filesystem snapshot length")
    device, inode, size, modified, changed, mode, attributes, links = _FORMAT.unpack_from(data)
    return Snapshot(device, int.from_bytes(inode, "little"), size,
                    int.from_bytes(modified, "little", signed=True), int.from_bytes(changed, "little", signed=True),
                    mode, attributes, links)


def seconds(nanoseconds: int) -> float:
    """A recorded time as ``os.stat_result.st_mtime`` gives it, to the last bit.

    Dividing by 1e9 rounds differently now and then, by 0.2 microseconds.
    """
    whole, rest = divmod(nanoseconds, 10**9)
    return whole + 1e-9 * rest


def renamed(before: Snapshot, after: Snapshot) -> bool:
    """Whether ``after`` is ``before`` with no more than the system's own rename (or new name) changed.

    That is the change time and, on Windows, the archive attribute: NTFS sets it on every renamed or linked file, and
    ``FILE_ATTRIBUTE_NORMAL`` goes with it (measured 2026-11-26: 0x80 became 0x20).
    """
    ignored = _ARCHIVE | _NORMAL
    return replace(after, changed_ns=before.changed_ns, attributes=after.attributes & ~ignored) == replace(
        before, attributes=before.attributes & ~ignored)


def link_identity(data: bytes) -> tuple[int, bytes, int]:
    """Device, file number and link count, for a walk over every file that needs nothing else.

    The file number is its 16 little-endian bytes, ``NO_FILE_NUMBER`` when the identity is unknown.
    Measured 2026-11-15 on 686,000 files: building a ``Snapshot`` per file took most of the 3.6 s the
    capacity ledger needed; with this the ledger takes 1.1 s and reports the same numbers.
    """
    if len(data) not in (_FORMAT.size, _FORMAT.size + _TIMES.size):
        raise ValueError("Invalid filesystem snapshot length")
    return _IDENTITY.unpack_from(data)


PLAIN_LENGTH, TIMED_LENGTH = _FORMAT.size, _FORMAT.size + _TIMES.size  # a record without and with file times
ALLOCATION_LENGTHS = frozenset((PLAIN_LENGTH, TIMED_LENGTH))
unpack_allocation = _ALLOCATION.unpack_from  # ``allocation_identity`` without the length check, for hot loops


def allocation_identity(data: bytes) -> tuple[int, bytes, int, int]:
    """Read only the recorded fields needed to estimate shared allocation and cloud files."""
    if len(data) not in (_FORMAT.size, _FORMAT.size + _TIMES.size):
        raise ValueError("Invalid filesystem snapshot length")
    return _ALLOCATION.unpack_from(data)


def snapshot_times(data: bytes | None) -> tuple[float | None, float | None]:
    """Optional recorded access/creation times; invalid, nonpositive or absent values stay unknown."""
    if data is None or len(data) != _FORMAT.size + _TIMES.size:
        return None, None
    accessed, created = _TIMES.unpack_from(data, _FORMAT.size)
    return (_usable_time(accessed), _usable_time(created))


def stable_snapshot(data: bytes) -> bytes:
    """Identity/size/change metadata only: optional access dates cannot invalidate a content read.

    On Windows a folder's own index size is left out (zero), whichever reader recorded it.
    """
    if len(data) not in (_FORMAT.size, _FORMAT.size + _TIMES.size):
        raise ValueError("Invalid filesystem snapshot length")
    stable = data[:_FORMAT.size]
    if sys.platform == "win32" and stat.S_ISDIR(int.from_bytes(stable[_MODE_FIELD], "little") & ~_LINK_FLAG):
        return stable[:_SIZE_FIELD.start] + _NO_SIZE + stable[_SIZE_FIELD.stop:]
    return stable


def folder_size_counts(snapshot: Snapshot) -> bool:
    """Whether a snapshot's own size means anything to compare: not for a Windows folder (its index size)."""
    return not (sys.platform == "win32" and snapshot.is_dir and not snapshot.is_link)


def same_file_metadata(recorded: bytes, current: bytes, *, windows_handle: bool = False) -> bool:
    """Compare all stable fields, allowing only the Windows path/handle ctime discrepancy."""
    before, after = stable_snapshot(recorded), stable_snapshot(current)
    if before == after:
        return True
    return (windows_handle and before[:_CHANGE_START] == after[:_CHANGE_START]
            and before[_CHANGE_END:] == after[_CHANGE_END:])


def _usable_time(value: float) -> float | None:
    return value if math.isfinite(value) and value > 0 else None


def path_metadata(info: os.stat_result, listed_attributes: int = 0) -> os.stat_result:
    """``info`` of a path with the recall-on-open attribute taken from its directory listing instead.

    Windows documents ``FILE_ATTRIBUTE_RECALL_ON_OPEN`` (0x40000) for directory listings only. A query
    of one path by name (``os.lstat`` since Python 3.12) can report the same bit for an ordinary file
    that no program has opened yet, and stops once one has. Measured 2026-11-14 on Windows 11: 1,606
    of 6,265 files of the SysWOW64 system folder had it, their listing and a query by handle did not, and
    the scan counted them as taking no space. Without a listing (the default) the bit is cleared.
    A file with no other attribute then reads as ``FILE_ATTRIBUTE_NORMAL``, which is what its listing
    and a query by handle report for it. The file table's ``INDEX_FLAGS`` are always cleared.
    """
    attributes = getattr(info, "st_file_attributes", 0)
    wanted = attributes & ~(RECALL_ON_OPEN | INDEX_FLAGS) | listed_attributes & RECALL_ON_OPEN
    if wanted == attributes:
        return info
    wanted = wanted or _NORMAL
    copy = SimpleNamespace(**{name: getattr(info, name) for name in dir(info) if name.startswith("st_")})
    copy.st_file_attributes = wanted
    return cast(os.stat_result, copy)


def stat_snapshot(path: str) -> bytes:
    """Read the entry without following a link, including Windows file identity."""
    return pack_snapshot(path_metadata(os.lstat(path)))
