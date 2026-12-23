"""What takes the space of a Windows drive that no scanned file accounts for; read-only.

A drive's used space is larger than the files in it: restore points, space Windows reserves, the file
table, the change journal and the folders' own name indexes appear in no file list. Each is read from the
system itself, none is derived from what is left over, and one that cannot be read stays unknown (None,
with the reason) instead of counting as zero. What remains after the known ones is reported as it is.

Nothing here changes anything: volume figures come from Windows calls on a handle opened for
``FILE_TRAVERSE`` only, restore points from a constant query run by System32 PowerShell.
Checked 2026-12-23 on Windows 11: an ordinary account reads everything but the restore points.
"""

from __future__ import annotations

import ctypes
import json
import os
import struct
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from je_file_tree.core.capacity import CapacityLedger
from je_file_tree.core.disks import _QueryError, _run, _windows_powershell
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.scanner import EXCLUDED
from je_file_tree.core.snapshot import unpack_allocation, unpack_snapshot

RESTORE_POINTS, RESERVED, FILE_TABLE, JOURNAL, FOLDER_INDEXES, SMALL_FILES = (
    "restore_points", "reserved", "file_table", "journal", "folder_indexes", "small_files")
COMPONENT_STORE, HIBERNATION, PAGE_FILES = "component_store", "hibernation", "page_files"
NEEDS_RIGHTS, UNAVAILABLE = "rights", "unavailable"
_VOLUME_DATA = 0x90064  # FSCTL_GET_NTFS_VOLUME_DATA
_NTFS = struct.Struct("<QQQQQIIIIqqqqq")
_TIMEOUT = 30.0
_WHOLE_DRIVE = ("estimated", "incomplete", "identity_unknown", "allocation_exceeds_used")
_MAX_COPIES = 1000
# NTFS keeps the data of a small enough file in the file table itself, where it takes no cluster, while a scan
# counts one (``core/allocation.py``). How small depends on the file's names and other attributes. Measured
# 2026-12-23 on 12,000 files each: on D: 98 % of files under 500 bytes and none over 750, on C: 46 % at 500 bytes.
# So a sample is asked what each file really takes; 1.2 GiB of D: and 1.5 GiB of C: were counted too much.
_SMALL = 750
_SAMPLE = 2000
# Constant: no value is ever put into it. Without administrator rights Windows refuses both classes.
_SCRIPT = (
    "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "@{storage=@(Get-CimInstance Win32_ShadowStorage | ForEach-Object { "
    "@{volume=$_.DiffVolume.DeviceID; allocated=$_.AllocatedSpace; most=$_.MaxSpace} }); "
    "copies=@(Get-CimInstance Win32_ShadowCopy | ForEach-Object { @{volume=$_.VolumeName} })} "
    "| ConvertTo-Json -Depth 4 -Compress")


@dataclass(frozen=True, slots=True)
class SpaceItem:
    """One source of used space; ``size`` is None while ``problem`` says why it could not be read."""

    key: str
    size: int | None
    problem: str = ""
    count: int | None = None  # restore points, or files
    listed: int | None = None  # what the file list shows, where the item itself takes less


@dataclass(frozen=True, slots=True)
class HiddenSpace:
    """Used space beside the files: ``outside`` appears in no file list, ``inside`` is part of the scan.

    ``small_files`` is a correction among ``outside`` and negative: the scan counted that much too much.
    """

    used: int
    files: int
    outside: tuple[SpaceItem, ...] = ()
    inside: tuple[SpaceItem, ...] = ()
    unread: int = 0  # folders the scan could not read or left out; what they hold is part of the rest

    @property
    def difference(self) -> int:
        """Used space no scanned file accounts for (negative when files share data the scan counted twice)."""
        return self.used - self.files

    @property
    def known(self) -> int:
        """The part of the difference the readable sources take."""
        return sum(item.size or 0 for item in self.outside)

    @property
    def rest(self) -> int:
        """What stays unexplained, the unknown sources included."""
        return self.difference - self.known


def can_explain(root: Node, ledger: CapacityLedger | None) -> bool:
    """Whether the scan covers a whole local NTFS drive, folders it could not read included."""
    if (sys.platform != "win32" or ledger is None or root.path is None or root.parent is not None
            or ledger.status not in _WHOLE_DRIVE or ledger.coverage.pending_folders
            or ledger.used is None):
        return False
    from je_file_tree.core.windows_trash import _volume  # noqa: PLC0415 - Windows only

    try:
        return os.path.normcase(_volume(root.path)[0]) == os.path.normcase(root.path)
    except (OSError, ValueError):
        return False


def explain(root: Node, ledger: CapacityLedger, *, administrator: bool,
            cancel: threading.Event | None = None) -> HiddenSpace | None:
    """Read every source for the drive ``root`` is a scan of; None when canceled. Run on a worker.

    Measured 2026-12-23: 4.9 s for a system drive of 1.8 million files, 2.1 s for 1.2 million on a data drive.
    """
    path = root.path or ""
    unread = ledger.coverage.inaccessible_folders + ledger.coverage.skipped_folders
    points = _restore_points(path, administrator, cancel)
    if cancel is not None and cancel.is_set():
        return None
    volume = _volume_items(path)
    walked = _walk(root, cancel)
    if walked is None:
        return None
    indexes, small, inside = walked
    outside = [*volume, indexes, _small_files(small, cancel)]
    if points.size and _holds_restore_points(root):  # read from the file table, their files are in the scan
        inside = (points, *inside)
    else:
        outside.insert(0, points)
    return HiddenSpace(ledger.used or 0, ledger.seen_allocated, tuple(outside), inside, unread)


def _holds_restore_points(root: Node) -> bool:
    return any(child.is_dir and not child.is_link and child.error is None and child.children
               and child.name.casefold() == "system volume information" for child in root.children)


def _small_files(files: list[Node], cancel: threading.Event | None) -> SpaceItem:
    """What the scan counted for files that live in the file table, from what a sample of them really takes."""
    from je_file_tree.core.windows_allocation import allocated_bytes  # noqa: PLC0415 - Windows only

    step = max(1, len(files) // _SAMPLE)
    asked = counted = taken = 0
    for node in files[::step]:
        if cancel is not None and cancel.is_set():
            break
        give_way()
        space = allocated_bytes(node.path or "")
        if space is not None:
            asked += 1
            counted += node.allocated
            taken += space if space >= node.allocated else 0
    if files and not asked:
        return SpaceItem(SMALL_FILES, None, UNAVAILABLE)
    share = 0.0 if not counted else 1 - taken / counted
    return SpaceItem(SMALL_FILES, -round(share * sum(node.allocated for node in files)), count=len(files))


def _restore_points(path: str, administrator: bool, cancel: threading.Event | None) -> SpaceItem:
    if not administrator:
        return SpaceItem(RESTORE_POINTS, None, NEEDS_RIGHTS)
    from je_file_tree.core.windows_trash import _volume  # noqa: PLC0415 - Windows only

    try:
        volume = _volume(path)[1]
        program = _windows_powershell()
        output = _run([program, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT], _TIMEOUT, cancel)
        if output is None:
            return SpaceItem(RESTORE_POINTS, None, UNAVAILABLE)
        return parse_restore_points(output.decode("utf-8-sig", "replace"), volume)
    except (_QueryError, OSError, ValueError):
        return SpaceItem(RESTORE_POINTS, None, UNAVAILABLE)


def parse_restore_points(text: str, volume: str) -> SpaceItem:
    """The space kept on ``volume`` (its ``{GUID}``) for restore points, and how many of them it has.

    :raises ValueError: when the answer is not the expected one
    """
    data = json.loads(text)
    if not isinstance(data, dict) or not all(isinstance(data.get(key), list) for key in ("storage", "copies")):
        raise ValueError("Unexpected restore point answer")
    wanted = volume.casefold()
    size = 0
    for row in data["storage"]:
        if not isinstance(row, dict) or type(row.get("allocated")) is not int or row["allocated"] < 0:
            raise ValueError("Unexpected restore point answer")
        if wanted in str(row.get("volume")).casefold():
            size += row["allocated"]
    copies = sum(isinstance(row, dict) and wanted in str(row.get("volume")).casefold()
                 for row in data["copies"][:_MAX_COPIES])
    return SpaceItem(RESTORE_POINTS, size, count=copies)


class _SpaceInformation(ctypes.Structure):
    """``DISK_SPACE_INFORMATION`` (Windows 10 1809 and later); amounts in allocation units."""

    _fields_ = [(name, ctypes.c_uint64) for name in (
        "total", "available", "pool_unavailable", "caller_total", "caller_available", "caller_pool_unavailable",
        "used", "reserved", "storage_reserve", "available_committed", "pool_available")] + [
        ("sectors", ctypes.c_uint32), ("sector_bytes", ctypes.c_uint32)]


def _volume_items(path: str) -> list[SpaceItem]:
    return [_item(RESERVED, _reserved, path), _item(FILE_TABLE, _file_table, path), _item(JOURNAL, _journal_size, path)]


def _item(key: str, read: Callable[[str], int], path: str) -> SpaceItem:
    try:
        size = read(path)
    except (OSError, ValueError, AttributeError):
        return SpaceItem(key, None, UNAVAILABLE)
    return SpaceItem(key, size) if size >= 0 else SpaceItem(key, None, UNAVAILABLE)


def _reserved(path: str) -> int:
    kernel = ctypes.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
    query = kernel.GetDiskSpaceInformationW  # AttributeError before Windows 10 1809: unknown
    query.argtypes, query.restype = [ctypes.c_wchar_p, ctypes.POINTER(_SpaceInformation)], ctypes.c_long
    found = _SpaceInformation()
    if query(path, ctypes.byref(found)):
        raise OSError("Windows did not report the drive's reserved space")
    return found.reserved * found.sectors * found.sector_bytes


def _with_volume(path: str, use: Callable[[Any, Any, int], int]) -> int:
    from je_file_tree.core import windows_watch  # noqa: PLC0415 - Windows only
    from je_file_tree.core.windows_trash import _volume  # noqa: PLC0415 - Windows only

    kernel = windows_watch._apis()
    handle = kernel.CreateFileW("\\\\?\\Volume" + _volume(path)[1], 0x20, 7, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return use(windows_watch, kernel, handle)
    finally:
        kernel.CloseHandle(handle)


def _file_table(path: str) -> int:
    def read(watch: Any, kernel: Any, handle: int) -> int:
        data = watch._control(kernel, handle, _VOLUME_DATA)
        if len(data) < _NTFS.size:
            raise ValueError("Incomplete NTFS volume data")
        return _NTFS.unpack_from(data)[9]
    return _with_volume(path, read)


def _journal_size(path: str) -> int:
    def read(watch: Any, kernel: Any, handle: int) -> int:
        _identifier, first, following = watch._journal(kernel, handle)
        return following - first
    return _with_volume(path, read)


@dataclass(slots=True)
class _Store:
    """The component store's files: several names of one file count once, and only the store's own at all."""

    listed: int = 0
    own: int = 0
    names: dict[bytes, list[int]] = field(default_factory=dict)  # file number -> names here, names in all, space

    def add(self, node: Node) -> None:
        self.listed += node.allocated
        if node.snapshot is None:
            self.own += node.allocated
            return
        _device, number, _attributes, links = unpack_allocation(node.snapshot)
        if links <= 1:
            self.own += node.allocated
        else:
            self.names.setdefault(number, [0, links, node.allocated])[0] += 1

    def item(self) -> SpaceItem:
        own = self.own + sum(space for here, links, space in self.names.values() if here >= links)
        return SpaceItem(COMPONENT_STORE, own, listed=self.listed)


def _walk(root: Node, cancel: threading.Event | None
          ) -> tuple[SpaceItem, list[Node], tuple[SpaceItem, ...]] | None:
    """The folders' own indexes, the small files, and the large system files and component store of the scan."""
    indexes = 0
    small: list[Node] = []
    store = _store_folder(root)
    counted = _Store()
    stack = [(root, False)]
    while stack:
        folder, in_store = stack.pop()
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        if folder.snapshot is not None:
            indexes += unpack_snapshot(folder.snapshot).size
        in_store = in_store or folder is store
        for child in folder.children:
            if child.is_dir:
                if not child.is_link and child.error != EXCLUDED:
                    stack.append((child, in_store))
                continue
            if 0 < child.size <= _SMALL <= child.allocated:
                small.append(child)
            if in_store and not child.is_link:
                counted.add(child)
    inside = [counted.item()] if store is not None else []
    files = {child.name.casefold(): child for child in root.children if not child.is_dir}
    if "hiberfil.sys" in files:
        inside.append(SpaceItem(HIBERNATION, files["hiberfil.sys"].allocated))
    pages = [files[name].allocated for name in ("pagefile.sys", "swapfile.sys") if name in files]
    if pages:
        inside.append(SpaceItem(PAGE_FILES, sum(pages)))
    return SpaceItem(FOLDER_INDEXES, indexes), small, tuple(inside)


def _store_folder(root: Node) -> Node | None:
    windows = os.path.normcase(os.environ.get("SYSTEMROOT", "C:\\Windows"))
    drive, name = os.path.splitdrive(windows)
    if os.path.normcase(root.path or "").rstrip("\\") != drive:
        return None
    folder: Node | None = root
    for part in (*name.strip("\\").split("\\"), "winsxs"):
        folder = next((child for child in folder.children if child.is_dir and not child.is_link
                       and child.name.casefold() == part), None) if folder is not None else None
    return folder
