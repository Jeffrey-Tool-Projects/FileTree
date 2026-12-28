"""Bounded local scan history using compatible saved-scan JSON and owned metadata retention."""

from __future__ import annotations

import hashlib
import ctypes
import json
import os
from pathlib import Path
import re
import stat
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, UTC
from typing import TextIO

from je_file_tree.core.compare import SavedFolder, SavedScan, child_key
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.export import JSON_FORMAT, ReportInput, _atomic_file, folder_json_pieces
from je_file_tree.core.node import Node
from je_file_tree.core.operation_journal import _lock
from je_file_tree.core.pacing import give_way
from je_file_tree.core.recurring import Baseline, MAX_BYTES as MAX_BASELINE_BYTES, dump_baseline, load_baseline
from je_file_tree.core.scanner import ScanOptions
from je_file_tree.core.snapshot import unpack_snapshot

DEFAULT_LIMIT = 1024 * 1024 * 1024
_HEADER_LIMIT = 65536
_ENTRY_LIMIT = 100000
_PERIOD_LIMIT = 1000
_KEY = re.compile(r"[0-9a-f]{64}\Z")
_NAME = re.compile(r"scan-[0-9]{20}-[0-9a-f]{32}\.json\Z")
_SUFFIX = ', "root":\n'
_CHILDREN = ', "children": ['
_MAX_DAYS = 36500


def _folder_json(root: Node, _depth: None) -> Iterator[str]:
    """The saved tree in pieces; each piece is written with a line break after it, like every chunk inside it."""
    return folder_json_pieces(root, "\n")


class HistoryCancelledError(Exception):
    """The caller stopped a history operation; no partial saved tree is published."""


class UnsupportedMeasurementError(ValueError):
    """A dated history entry uses an unknown measurement contract."""


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """A bounded header read, with logical/allocation totals and incomplete coverage visibility."""

    path: Path
    root: str
    saved: str
    size: int
    allocated: int
    incomplete: bool
    disk_bytes: int
    measurement: Measurement | None = None
    measurement_issue: str | None = None

    def sort_key(self) -> tuple[datetime, str]:
        return datetime.fromisoformat(self.saved), self.path.name


@dataclass(frozen=True, slots=True)
class Measurement:
    """Comparable named logical bytes and scan inclusion rules for one root identity."""

    version: int
    semantics: str
    include_hidden: bool
    exclusions: tuple[str, ...]
    device: int
    inode: int


def _measurement(value: object) -> Measurement:
    if isinstance(value, dict) and type(value.get("version")) is int and value["version"] != 1:
        raise UnsupportedMeasurementError("Unsupported history measurement version")
    if (not isinstance(value, dict) or set(value) != {"version", "semantics", "include_hidden",
                                                  "exclusions", "device", "inode"}
            or type(value.get("version")) is not int or value.get("semantics") != "named-logical-bytes/1"
            or type(value.get("include_hidden")) is not bool or not isinstance(value.get("exclusions"), list)
            or not all(isinstance(item, str) for item in value["exclusions"])
            or type(value.get("device")) is not int or type(value.get("inode")) is not int
            or value["device"] <= 0 or value["inode"] <= 0):
        raise ValueError("Invalid history measurement metadata")
    return Measurement(1, "named-logical-bytes/1", value["include_hidden"], tuple(value["exclusions"]),
                       value["device"], value["inode"])


def _scan_measurement(root: Node, options: ScanOptions | None) -> Measurement | None:
    if options is None or root.snapshot is None:
        return None
    identity = unpack_snapshot(root.snapshot).identity
    if not all(identity):
        return None
    return Measurement(1, "named-logical-bytes/1", options.include_hidden, options.exclude, *identity)


@dataclass(frozen=True, slots=True)
class HistoryRead:
    """Latest entries in chronological order, complete count and rejected metadata count."""

    entries: list[HistoryEntry]
    count: int
    invalid: int


@dataclass(frozen=True, slots=True)
class HistoryPeriod:
    """Chronological selected headers after time filtering and the display cap."""

    entries: tuple[HistoryEntry, ...]
    count: int
    invalid: int
    truncated: bool


def root_key(path: str) -> str:
    """Hash the normalized absolute selected path; Windows casing aliases share one bucket."""
    normalized = os.path.normcase(os.path.abspath(path))
    return hashlib.sha256(normalized.encode("utf-8", errors="surrogatepass")).hexdigest()


def _check(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise HistoryCancelledError


def _directory(path: Path, *, create: bool = False) -> bool:
    if create:
        path.mkdir(parents=True, exist_ok=True)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise OSError("History directory is a link or is not a directory")
    return True


def _header(stream: TextIO, path: Path, info: os.stat_result) -> HistoryEntry:
    line = stream.readline(_HEADER_LIMIT + 1)
    if len(line) > _HEADER_LIMIT or not line.endswith(_SUFFIX):
        raise ValueError("Invalid history header")
    data = json.loads(line[:-len(_SUFFIX)] + "}")
    history = data.get("history")
    if not isinstance(history, dict) or data.get("format") != JSON_FORMAT:
        raise ValueError("Not a compatible scan history")
    if history.get("format") != "file-tree-history/1" or history.get("id") != path.name:
        raise ValueError("Not owned scan-history metadata")
    root, saved = history.get("root"), data.get("saved")
    if not isinstance(root, str) or not os.path.isabs(root) or root_key(root) != path.parent.name:
        raise ValueError("History root does not match its bucket")
    if not isinstance(saved, str) or datetime.fromisoformat(saved).tzinfo is None:
        raise ValueError("Invalid history date")
    for key in ("size", "allocated"):
        if type(history.get(key)) is not int or history[key] < 0:
            raise ValueError("Invalid history total")
    if type(history.get("incomplete")) is not bool:
        raise ValueError("Invalid history coverage")
    measurement, issue = None, None
    if "measurement" in history:
        try:
            measurement = _measurement(history["measurement"])
        except UnsupportedMeasurementError:
            issue = "unsupported"
        except ValueError:
            issue = "invalid"
    return HistoryEntry(path, root, saved, history["size"], history["allocated"], history["incomplete"],
                        info.st_size, measurement, issue)


def _read_entry(path: Path, directory_fd: int | None = None) -> HistoryEntry:
    info = path.lstat() if directory_fd is None else os.stat(path.name, dir_fd=directory_fd, follow_symlinks=False)
    if (not _NAME.fullmatch(path.name) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Not a private regular history file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path if directory_fd is None else path.name, flags, dir_fd=directory_fd)
    with os.fdopen(descriptor, encoding="utf-8") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("History file changed while opening")
        return _header(stream, path, opened)


@contextmanager
def _pinned_directory(path: Path, parent_fd: int | None = None) -> Iterator[int | None]:
    """Anchor POSIX retention to directory descriptors; prevent Windows directory rename/delete."""
    if os.name == "nt":
        with _windows_directory(path):
            yield None
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(path if parent_fd is None else path.name, flags, dir_fd=parent_fd)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def _windows_directory(path: Path) -> Iterator[None]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                  ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.GetFileInformationByHandleEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    kernel.GetFileInformationByHandleEx.restype = ctypes.c_int
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    # GENERIC_READ, READ|WRITE sharing (no DELETE), OPEN_EXISTING, BACKUP_SEMANTICS|OPEN_REPARSE_POINT.
    handle = kernel.CreateFileW(str(path), 0x80000000, 3, None, 3, 0x02200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attributes = (ctypes.c_uint32 * 2)()
        if not kernel.GetFileInformationByHandleEx(handle, 9, ctypes.byref(attributes), ctypes.sizeof(attributes)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not attributes[0] & 0x10 or attributes[0] & 0x400:
            raise OSError("History directory handle is a reparse point or not a directory")
        yield
    finally:
        kernel.CloseHandle(handle)


class ScanHistory:
    """Atomically store folder metadata; enforce a global byte cap only on recognized owned entries."""

    def __init__(self, directory: str | os.PathLike[str], *, max_bytes: int = DEFAULT_LIMIT,
                 max_days: int = 0) -> None:
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("History byte limit must be positive")
        if type(max_days) is not int or not 0 <= max_days <= _MAX_DAYS:
            raise ValueError("History retention must be 0 (keep) to 36500 days")
        self.directory, self.max_bytes, self.max_days = Path(directory), max_bytes, max_days

    def save(self, root: Node, *, cancel: threading.Event | None = None,
             baseline: Baseline | None = None, options: ScanOptions | None = None,
             coverage: Coverage | None = None) -> HistoryEntry:
        """Save a stable completed tree on its scan worker; retain globally across root buckets.

        ``coverage`` is the survey of this same tree when the caller has just made one (the walk took
        0.7 s on 325,000 folders, measured 2026-11-15); it is made here otherwise.

        A scan exceeding the cap is refused before publication. Cancellation preserves prior entries.
        Coverage errors are recorded; partial scans must be rejected by the caller before invoking this.
        """
        _check(cancel)
        if root.path is None:
            raise ValueError("Save individual source roots for history; the virtual root has no path")
        _directory(self.directory, create=True)
        lock = self.directory / ".history-lock"
        try:
            lock_info = lock.lstat()
        except FileNotFoundError:
            lock_info = None
        if lock_info is not None and (not stat.S_ISREG(lock_info.st_mode) or lock_info.st_nlink != 1
                                      or getattr(lock_info, "st_file_attributes", 0) & 0x400):
            raise OSError("History lock is linked or not a regular file")
        with _lock(lock):
            bucket = self.directory / root_key(root.path)
            _directory(bucket, create=True)
            name, saved = _new_observation(bucket)
            target = bucket / name
            coverage = coverage or coverage_of(root, cancel=cancel)
            _check(cancel)
            if coverage is None:
                raise HistoryCancelledError
            header = {"format": JSON_FORMAT, "saved": saved,
                      "history": {"format": "file-tree-history/1", "id": name, "root": root.path,
                                  "size": root.size, "allocated": root.allocated,
                                  "incomplete": not coverage.complete or bool(coverage.unsafe)}}
            measurement = _scan_measurement(root, options)
            if measurement is not None:
                header["history"]["measurement"] = {
                    "version": measurement.version, "semantics": measurement.semantics,
                    "include_hidden": measurement.include_hidden, "exclusions": list(measurement.exclusions),
                    "device": measurement.device, "inode": measurement.inode,
                }
            if baseline is not None:
                if baseline.root != root.path or baseline.size != root.size:
                    raise ValueError("Recurring baseline does not match the saved root")
                text = dump_baseline(replace(baseline, saved=header["saved"]))
                if len(text) > MAX_BASELINE_BYTES:
                    raise ValueError("Recurring baseline exceeds its metadata limit")
                header["recurring"] = json.loads(text)
            header_text = json.dumps(header, ensure_ascii=False)[:-1] + _SUFFIX
            header_bytes = header_text.encode("utf-8", errors="backslashreplace")
            encoded = header_bytes.decode("utf-8")
            if len(encoded) > _HEADER_LIMIT:
                raise ValueError("History header exceeds the limit")
            with _atomic_file(target, encoding="utf-8") as stream:
                stream.write(encoded)
                size = len(header_bytes)
                for chunk in _folder_json(root, None):
                    _check(cancel)
                    chunk_size = len(chunk) if chunk.isascii() else len(chunk.encode("utf-8", "backslashreplace"))
                    size += chunk_size + 1
                    if size + 2 > self.max_bytes:
                        raise ValueError("Scan metadata exceeds the configured history byte limit")
                    stream.write(chunk + "\n")
                _check(cancel)
                stream.write("}\n")
            self._retain(target, None)
            return _read_entry(target)

    def _entries(self, cancel: threading.Event | None, *,
                 buckets: set[str] | None = None) -> tuple[list[HistoryEntry], int]:
        entries, invalid, examined = [], 0, 0
        if not _directory(self.directory):
            return entries, invalid
        for bucket in self.directory.iterdir():
            _check(cancel)
            give_way()
            if not _KEY.fullmatch(bucket.name) or buckets is not None and bucket.name not in buckets:
                continue
            if not _directory(bucket):
                continue
            for path in bucket.iterdir():
                _check(cancel)
                examined += 1
                if examined > _ENTRY_LIMIT:
                    raise OSError("History inventory exceeds the entry limit")
                if not _NAME.fullmatch(path.name):
                    continue
                try:
                    entries.append(_read_entry(path))
                except (OSError, ValueError, UnicodeError, RecursionError):
                    invalid += 1
        return entries, invalid

    def read(self, root: str, *, limit: int = 1000, cancel: threading.Event | None = None) -> HistoryRead:
        """Read only small headers on a worker; chart/table rows are bounded, total counts are complete."""
        entries, invalid = self._entries(cancel)
        key = root_key(root)
        matching = sorted((entry for entry in entries if entry.path.parent.name == key),
                          key=HistoryEntry.sort_key)
        return HistoryRead(matching[-max(1, limit):], len(matching), invalid)

    def endpoints(self, roots: tuple[str, ...], *, start: datetime, end: datetime,
                  cancel: threading.Event | None = None) -> dict[str, tuple[HistoryEntry, HistoryEntry]]:
        """Read the first and last headers of each selected root in [start, end) in one inventory pass."""
        if start.tzinfo is None or end.tzinfo is None or start >= end:
            raise ValueError("Invalid observation period")
        selected = {root_key(root): root for root in roots}
        limits: dict[str, tuple[HistoryEntry, HistoryEntry]] = {}
        _check(cancel)
        entries, invalid = self._entries(cancel, buckets=set(selected))
        if invalid:
            raise ValueError("History includes unreadable observations")
        for entry in entries:
            _check(cancel)
            root = selected.get(entry.path.parent.name)
            if root is None or not start <= datetime.fromisoformat(entry.saved) < end:
                continue
            first, last = limits.get(root, (entry, entry))
            limits[root] = min(first, entry, key=HistoryEntry.sort_key), max(last, entry, key=HistoryEntry.sort_key)
        return limits

    def period(self, root: str, *, start: datetime | None = None, end: datetime | None = None,
               limit: int = 1000, cancel: threading.Event | None = None) -> HistoryPeriod:
        """Select owned root headers by actual UTC instant before bounding the result."""
        if type(limit) is not int or not 1 <= limit <= _PERIOD_LIMIT:
            raise ValueError("History period limit must be 1–1000")
        if any(value is not None and value.tzinfo is None for value in (start, end)):
            raise ValueError("History period requires timezone-aware dates")
        if start is not None and end is not None and start >= end:
            raise ValueError("History period start must precede end")
        entries, invalid = self._entries(cancel)
        key = root_key(root)
        matching = []
        for entry in entries:
            _check(cancel)
            if entry.path.parent.name != key:
                continue
            instant = datetime.fromisoformat(entry.saved)
            if (start is None or instant >= start) and (end is None or instant < end):
                matching.append(entry)
        matching.sort(key=HistoryEntry.sort_key)
        return HistoryPeriod(tuple(matching[-limit:]), len(matching), invalid, len(matching) > limit)

    def _retain(self, latest: Path, cancel: threading.Event | None) -> None:
        """Drop the oldest owned entries over the byte cap, then those older than ``max_days``.

        Age retention always keeps each root's newest entry, so a later scan still has something to compare
        with; the byte cap may remove even that one, except the entry just saved.
        """
        entries, _invalid = self._entries(cancel)
        total = sum(entry.disk_bytes for entry in entries)
        removed: set[Path] = set()
        for entry in sorted(entries, key=HistoryEntry.sort_key):
            _check(cancel)
            if total <= self.max_bytes:
                break
            if entry.path == latest:
                continue
            self._remove(entry)
            removed.add(entry.path)
            total -= entry.disk_bytes
        if self.max_days:
            self._expire([entry for entry in entries if entry.path not in removed], latest, cancel)

    def _expire(self, entries: list[HistoryEntry], latest: Path, cancel: threading.Event | None) -> None:
        cutoff = datetime.now(UTC) - timedelta(days=self.max_days)
        newest: dict[Path, HistoryEntry] = {}
        for entry in entries:
            kept = newest.get(entry.path.parent)
            if kept is None or HistoryEntry.sort_key(entry) > HistoryEntry.sort_key(kept):
                newest[entry.path.parent] = entry
        for entry in entries:
            _check(cancel)
            if (entry.path != latest and newest[entry.path.parent] is not entry
                    and datetime.fromisoformat(entry.saved) < cutoff):
                self._remove(entry)

    def _remove(self, entry: HistoryEntry) -> None:
        with (_pinned_directory(self.directory) as root_fd,
              _pinned_directory(entry.path.parent, root_fd) as bucket_fd):
            if _read_entry(entry.path, bucket_fd) != entry:
                raise OSError("History entry changed before retention")
            # Only recognized metadata in the anchored bucket, never its recorded source path.
            os.unlink(entry.path if bucket_fd is None else entry.path.name, dir_fd=bucket_fd)


# Characters that would turn one saved name into a path. A backslash is an ordinary name character
# on POSIX, so a tree saved there must load again (only Windows treats it as a separator).
_NAME_SEPARATORS = tuple({"/", "\0", os.sep, os.altsep or "/"})


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _new_observation(bucket: Path) -> tuple[str, str]:
    """A new entry name and its saved instant, at least a microsecond after every one already saved here.

    Called under the history lock. A coarse clock (Windows on Python 3.11 ticks every 15.6 ms) gave two
    quick saves the same instant, and which one was the latest then fell to their random names.
    """
    newest = max((int(path.name[5:25]) for path in bucket.iterdir() if _NAME.fullmatch(path.name)), default=0)
    instant = max(time.time_ns(), newest // 1000 * 1000 + 1000)
    saved = (_EPOCH + timedelta(microseconds=instant // 1000)).isoformat(timespec="microseconds")  # exact
    return f"scan-{instant:020d}-{uuid.uuid4().hex}.json", saved


def _folder_record(piece: str, entry: HistoryEntry, is_root: bool) -> tuple[dict, bool]:
    opened = piece.endswith(_CHILDREN)
    data = json.loads(piece[:-len(_CHILDREN)] + "}" if opened else piece)
    if not isinstance(data, dict) or not isinstance(data.get("name"), str) or type(data.get("size")) is not int:
        raise ValueError("Invalid history folder")
    if data["size"] < 0:
        raise ValueError("Invalid history folder size")
    if not is_root and (not data["name"] or data["name"] in {".", ".."}
                        or any(character in data["name"] for character in _NAME_SEPARATORS)):
        raise ValueError("Invalid history folder name")
    if is_root and (data["name"] != entry.root or data["size"] != entry.size):
        raise ValueError("History root does not match its header")
    return data, opened


def load_history(entry: HistoryEntry, *, cancel: threading.Event | None = None) -> SavedScan:
    """Read the owned line-oriented saved JSON iteratively, including trees deeper than json.loads accepts."""
    if _read_entry(entry.path) != entry:
        raise ValueError("History changed; refresh the view")
    folders, stack, seen_root = {}, [], False
    omissions: set[str] = set()
    with entry.path.open(encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        _header(stream, entry.path, info)
        source = ReportInput(os.path.realpath(entry.path), info)
        for line in iter(lambda: stream.readline(_HEADER_LIMIT + 1), ""):
            _check(cancel)
            give_way()
            if len(line) > _HEADER_LIMIT:
                raise ValueError("History folder record exceeds the limit")
            piece = line.rstrip("\n")
            if piece == ", ":
                continue
            if piece == "]}":
                if not stack:
                    raise ValueError("Invalid history nesting")
                stack.pop()
                continue
            if piece == "}":
                if stack or not seen_root or stream.read(1):
                    raise ValueError("Incomplete history tree")
                return SavedScan(entry.root, entry.saved, folders, partial=entry.incomplete or bool(omissions),
                                 omissions=frozenset(omissions), source=source, _check_cancel=lambda: _check(cancel))
            data, opened = _folder_record(piece, entry, not seen_root)
            if seen_root and not stack:
                raise ValueError("Invalid history root")
            parent, parent_key = stack[-1] if stack else ("", "")
            name = data["name"] if seen_root else ""
            path = f"{parent}/{name}" if parent else name
            lookup = child_key(parent_key, name)
            key = path if lookup == path else lookup
            if key in folders:
                raise ValueError("Ambiguous folder paths in history")
            folders[key] = SavedFolder(path, data["size"], len(stack), _parent=parent_key)
            if data.get("error") is not None:
                omissions.add(key)
            seen_root = True
            if opened:
                stack.append((path, key))
    raise ValueError("Truncated history tree")


def load_recurring(entry: HistoryEntry) -> Baseline | None:
    """Read optional bounded historical observations, bound to this exact owned history header."""
    if _read_entry(entry.path) != entry:
        raise ValueError("History changed; refresh recurring observations")
    with entry.path.open(encoding="utf-8") as stream:
        line = stream.readline(_HEADER_LIMIT + 1)
        if len(line) > _HEADER_LIMIT or not line.endswith(_SUFFIX):
            raise ValueError("Invalid history header")
        data = json.loads(line[:-len(_SUFFIX)] + "}")
    if "recurring" not in data:
        return None
    baseline = load_baseline(json.dumps(data["recurring"], ensure_ascii=True, separators=(",", ":")))
    if (baseline.root != entry.root or baseline.saved != entry.saved or baseline.size != entry.size
            or baseline.complete == entry.incomplete):
        raise ValueError("Recurring observations do not match the saved history")
    return baseline
