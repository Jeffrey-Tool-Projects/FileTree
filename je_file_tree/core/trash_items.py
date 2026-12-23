"""What is in a drive's Recycle Bin or Trash: each item's name, where it came from, its size and when.

Read only. On Windows each item has a small receipt, ``$I…``, next to its payload ``$R…`` in the
current user's ``<drive>\\$Recycle.Bin\\<SID>`` folder: the original path, the size and the deletion
time; only receipts are read, never payloads. A freedesktop Trash (Linux) keeps the same in
``info/<name>.trashinfo``; a payload's size is read from the payload itself without following links
and only for a file. The macOS Trash keeps no receipts, so it lists names and file sizes only.

Nothing here follows a link, walks into a deleted folder or changes anything. A listing stops at
``limit`` items and says so (``complete`` False), as it does when a folder cannot be read.
"""

from __future__ import annotations

import ctypes
import os
import stat
import struct
import sys
import threading
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from je_file_tree.core.trash_size import _locations

LIMIT = 20_000  # items listed at most; a bin with more says the list is incomplete
_RECEIPT_MAX = 64 * 1024  # bytes a Windows receipt can take (a long path at most)
_FILETIME_EPOCH = 116_444_736_000_000_000  # 1601-01-01 to 1970-01-01, in 100 ns steps
_HEADER, _COUNTED = 24, 28  # receipt bytes before the path: version, size, time (and a length in version 2)
_FIXED_PATH, _COUNTED_PATH = 1, 2  # receipt versions: a 260-character path, a path with its own length


@dataclass(frozen=True, slots=True)
class TrashItem:
    """One deleted entry. Unknown values are empty (``original``) or None (``size``, ``deleted``)."""

    name: str
    original: str
    size: int | None
    deleted: float | None  # seconds since the epoch
    payload: str = ""  # where the entry lies in the bin; empty when no receipt says where it came from


@dataclass(frozen=True, slots=True)
class TrashListing:
    """The items found, whether that is all of them, and why not when it is not.

    ``orphans``: receipts whose deleted entry is no longer there (something removed the payload and left
    the receipt). The system shows no item for them, so neither does the list; they are only counted.
    """

    items: tuple[TrashItem, ...]
    complete: bool
    error: str = ""
    orphans: int = 0


def list_trash(root: str, *, cancel: threading.Event | None = None, limit: int = LIMIT) -> TrashListing:
    """The current user's deleted items on the drive or volume ``root`` (``C:\\``, ``/``, a mount point)."""
    try:
        if sys.platform == "win32":
            return _windows(root, cancel, limit)
        return _posix(root, cancel, limit)
    except OSError as error:
        return TrashListing((), False, str(error))


def parse_receipt(data: bytes) -> TrashItem:
    """A Windows ``$I`` receipt: version 1 (Vista to 8.1, a fixed 260-character path) or 2 (10 and later).

    :raises ValueError: when the bytes are not a receipt
    """
    if len(data) < _HEADER:
        raise ValueError("Recycle Bin receipt is too short")
    version, size, filetime = struct.unpack_from("<qqq", data, 0)
    if version == _FIXED_PATH:
        raw = data[_HEADER:_HEADER + 520]
    elif version == _COUNTED_PATH:
        if len(data) < _COUNTED:
            raise ValueError("Recycle Bin receipt is too short")
        (characters,) = struct.unpack_from("<I", data, _HEADER)
        raw = data[_COUNTED:_COUNTED + 2 * characters]
    else:
        raise ValueError(f"Unknown Recycle Bin receipt version {version}")
    original = raw.decode("utf-16-le", errors="replace").split("\0", 1)[0]
    if not original:
        raise ValueError("Recycle Bin receipt names no original path")
    deleted = (filetime - _FILETIME_EPOCH) / 10_000_000 if filetime > _FILETIME_EPOCH else None
    name = original.rstrip("\\/").rsplit("\\", 1)[-1] or original
    return TrashItem(name, original, size if size >= 0 else None, deleted)


def read_receipt(payload: str) -> TrashItem:
    """The item whose ``$R…`` entry in a Windows bin is ``payload``, read from the receipt beside it.

    :raises ValueError: when the receipt is not one
    :raises OSError: when it cannot be read
    """
    folder, name = os.path.split(payload)
    return replace(parse_receipt(_read_small(os.path.join(folder, "$I" + name[2:]))), payload=payload)


def parse_trashinfo(text: str, name: str) -> TrashItem:
    """A freedesktop ``.trashinfo`` file for the payload ``name`` (its size is read separately)."""
    values: dict[str, str] = {}
    inside = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            inside = line == "[Trash Info]"
        elif inside and "=" in line:
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), value.strip())
    original = unquote(values.get("Path", ""))
    deleted = None
    if values.get("DeletionDate"):
        try:
            deleted = datetime.fromisoformat(values["DeletionDate"]).timestamp()
        except ValueError:
            deleted = None
    shown = original.rstrip("/").rsplit("/", 1)[-1] if original else name
    return TrashItem(shown or name, original, None, deleted)


def _windows(root: str, cancel: threading.Event | None, limit: int) -> TrashListing:
    folder = Path(root) / "$Recycle.Bin" / _current_sid()
    try:
        entries = list(os.scandir(folder))
    except FileNotFoundError:
        return TrashListing((), True)  # this user never recycled anything on the drive
    payloads = {entry.name[2:] for entry in entries if entry.name.startswith("$R")}
    items, problems, orphans = [], 0, 0
    for entry in entries:
        if cancel is not None and cancel.is_set():
            return TrashListing(tuple(items), False, "cancelled", orphans)
        if not entry.name.startswith("$I") or entry.is_symlink() or not entry.is_file(follow_symlinks=False):
            continue
        if entry.name[2:] not in payloads:
            orphans += 1
            continue
        if len(items) >= limit:
            return TrashListing(tuple(items), False, f"more than {limit} items", orphans)
        try:
            items.append(read_receipt(str(folder / ("$R" + entry.name[2:]))))
        except (OSError, ValueError):
            problems += 1
    return TrashListing(tuple(items), problems == 0, f"{problems} receipts could not be read" if problems else "",
                        orphans)


def _posix(root: str, cancel: threading.Event | None, limit: int) -> TrashListing:
    if sys.platform == "darwin":
        return _mac(root, cancel, limit)
    home = Path.home()
    data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    base = data_home / "Trash" if os.path.realpath(root) == os.path.realpath(_mount_of(home)) else (
        Path(root) / f".Trash-{os.getuid()}")
    return _freedesktop(base, cancel, limit)


def _freedesktop(base: Path, cancel: threading.Event | None, limit: int) -> TrashListing:
    info, files = base / "info", base / "files"
    try:
        entries = list(os.scandir(info))
    except FileNotFoundError:
        return TrashListing((), True)
    items, problems, orphans = [], 0, 0
    for entry in entries:
        if cancel is not None and cancel.is_set():
            return TrashListing(tuple(items), False, "cancelled", orphans)
        if not entry.name.endswith(".trashinfo") or not entry.is_file(follow_symlinks=False):
            continue
        name = entry.name[:-len(".trashinfo")]
        if not os.path.lexists(files / name):
            orphans += 1
            continue
        if len(items) >= limit:
            return TrashListing(tuple(items), False, f"more than {limit} items", orphans)
        try:
            item = parse_trashinfo(_read_small(entry.path).decode("utf-8", errors="replace"), name)
        except OSError:
            problems += 1
            continue
        items.append(TrashItem(item.name, item.original, _file_size(files / name), item.deleted, str(files / name)))
    return TrashListing(tuple(items), problems == 0, f"{problems} receipts could not be read" if problems else "",
                        orphans)


def _mac(root: str, cancel: threading.Event | None, limit: int) -> TrashListing:
    """The Trash folders Finder keeps for ``root``: the home Trash on its volume and ``.Trashes/<uid>``.

    The same folders ``trash_size`` measures for that volume, so a row's list and its total agree.
    """
    home = Path.home()
    items: list[TrashItem] = []
    for folder in _locations(Path(root), home, home, os.getuid(), "darwin"):
        listing = _plain(folder, cancel, limit - len(items))
        items.extend(listing.items)
        if not listing.complete:
            error = f"more than {limit} items" if listing.error.startswith("more than") else listing.error
            return TrashListing(tuple(items), False, error)
    return TrashListing(tuple(items), True)


def _plain(folder: Path, cancel: threading.Event | None, limit: int) -> TrashListing:
    try:
        entries = list(os.scandir(folder))
    except FileNotFoundError:
        return TrashListing((), True)
    items = []
    for entry in entries:
        if cancel is not None and cancel.is_set():
            return TrashListing(tuple(items), False, "cancelled")
        if entry.name == ".DS_Store":
            continue
        if len(items) >= limit:
            return TrashListing(tuple(items), False, f"more than {limit} items")
        items.append(TrashItem(entry.name, "", _file_size(Path(entry.path)), None))
    return TrashListing(tuple(items), True)


def _read_small(path: str | os.PathLike[str]) -> bytes:
    with open(path, "rb") as receipt:
        data = receipt.read(_RECEIPT_MAX + 1)
    if len(data) > _RECEIPT_MAX:
        raise ValueError("Recycle Bin receipt is too large")
    return data


def _file_size(path: Path) -> int | None:
    """A payload's size when it is an ordinary file; None for a folder, a link or anything unreadable."""
    try:
        info = path.lstat()
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None


def _mount_of(path: Path) -> Path:
    path = path.resolve()
    while not os.path.ismount(path) and path.parent != path:
        path = path.parent
    return path


def _current_sid() -> str:
    """The string SID of the user running FileTree (``S-1-5-21-…``), from the process token."""
    from ctypes import wintypes  # noqa: PLC0415 - Windows only

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD))
    advapi32.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        needed = wintypes.DWORD()
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))  # TokenUser
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, 1, buffer, needed, ctypes.byref(needed)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER.User.Sid
        text = wintypes.LPWSTR()
        if not advapi32.ConvertSidToStringSidW(ctypes.c_void_p(sid), ctypes.byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return text.value or ""
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)
