"""Read a folder tree into ``Node`` objects.

Several worker threads read folders at the same time: listing a folder spends
most of its time waiting on the file system with the interpreter lock
released, so on a disk with many folders the waits overlap. The walk never
follows links (symlinks and Windows junctions are recorded with size 0, so a
link loop cannot make a scan run forever), and it keeps going past folders it
cannot read: those get ``Node.error`` and an entry in ``ScanResult.errors``.

The tree can be shown while it is being read (``on_root`` hands out the root
first): whenever a folder has been listed, its files are added to the totals
of every folder above it, so sizes grow as the scan goes. Children are only
ever appended during the scan; once every folder is read, the totals are
added up again bottom-up and each folder's children sorted largest first.
"""

from __future__ import annotations

import errno
import os
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import TypeVar, cast

from je_file_tree.core import mft_scan, native_scan
from je_file_tree.core.allocation import Allocation, OrdinaryAllocation, allocation_for, ordinary_allocation
from je_file_tree.core.cpu_load import WorkerGovernor
from je_file_tree.core.exclusions import Excluded, exclusion_test
from je_file_tree.core.node import EXCLUDED, PACE_EVERY, Node
from je_file_tree.core.hard_links import HardLinkAccounting, account_hard_links
from je_file_tree.core.owner_id import file_owner
from je_file_tree.core.mounts import MOUNT_BOUNDARY, MountChangedError, MountSurvey, boundary_path, mount_points
from je_file_tree.core.pacing import give_way
from je_file_tree.core.priority import background_priority
from je_file_tree.core.scan_paths import read_path
from je_file_tree.core.snapshot import link_identity, pack_snapshot, path_metadata, stat_snapshot, unpack_snapshot
from je_file_tree.core.storage_kind import storage_kind

# Windows reparse tags of links that must not be followed. A junction (and a
# volume mounted into a folder) is a mount point; ``is_symlink()`` is False for
# it, and ``is_dir(follow_symlinks=False)`` is True, so only the tag tells.
_IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
_IO_REPARSE_TAG_SYMLINK = 0xA000000C
_LINK_REPARSE_TAGS = frozenset({_IO_REPARSE_TAG_MOUNT_POINT, _IO_REPARSE_TAG_SYMLINK})
_FILE_ATTRIBUTE_HIDDEN = 0x2

# Measured on an SSD (warm cache): 1 thread 1.27 s, 2 0.88 s, 4 0.67 s, 8 0.72 s for
# 62k files; past four the threads mostly wait for the interpreter lock.
DEFAULT_WORKERS = min(4, os.cpu_count() or 1)
MAX_SCAN_WORKERS = 32
_DEVICE_LIMITS = {"hdd": 2, "usb": 2, "removable": 2, "network": 4, "ssd": 4}
_CANCEL_BATCH = 32
_Entry = TypeVar("_Entry")
_Task = TypeVar("_Task")


_PAUSE_STEP = 0.05  # s between two looks at ``pause`` while a table walk is paused
_NAME_BUDGET = 65_536  # split across workers, never retained beyond this scan
_NAMES_PER_WORKER = 16_384

# The common reasons are worded here instead of taken from the OS, whose text
# is in the system's language (a Chinese Windows answers 存取被拒。 in an
# English window); the GUI translates these, exports keep them as they are.
ACCESS_DENIED = "access denied"
NOT_FOUND = "not found"
PATH_TOO_LONG = "path too long"
_REASON_BY_ERRNO = {errno.EACCES: ACCESS_DENIED, errno.EPERM: ACCESS_DENIED, errno.ENOENT: NOT_FOUND,
                    errno.ENAMETOOLONG: PATH_TOO_LONG}
_WINDOWS_PATH_TOO_LONG = 206  # ERROR_FILENAME_EXCED_RANGE

# ``Node.error`` of a folder the scan never got to because it was stopped.
NOT_SCANNED = "not scanned: the scan was stopped first"
HIDDEN_OMITTED = "excluded: hidden entries omitted"
PARTIAL_FOLDER = "incomplete: some entries could not be read"
KEPT = "kept: read before and not read again"  # a subfolder ``ScanOptions.keep`` names (``core/refresh.py``)


class ScanCancelledError(Exception):
    """Raised by ``scan`` when its ``cancel`` event is set.

    ``partial`` is what was read before the stop, added up and sorted like a
    finished scan; folders never read have ``error == NOT_SCANNED`` (when the
    stop came before anything was read, that is the root itself).
    """

    def __init__(self, partial: ScanResult | None = None) -> None:
        super().__init__("scan cancelled")
        self.partial = partial


@dataclass(frozen=True, slots=True)
class ScanOptions:
    """What a scan includes and how many folders it reads at once.

    ``count_hard_links`` adds counted totals from recorded identities without changing named bytes.
    ``adaptive`` makes ``workers`` an upper limit. Folder scans also respect the storage
    device limit and back off under CPU load (see ``core/cpu_load.py``).
    """

    include_hidden: bool = True
    workers: int = DEFAULT_WORKERS
    exclude: tuple[str, ...] = ()  # folder name patterns and folder paths to skip (see core/exclusions.py)
    gentle: bool = False
    file_times: bool = False
    windows_owners: bool = False
    exact_windows_allocation: bool = False
    count_hard_links: bool = False
    # How a scan is paced, not what it includes: presets, templates and restart hand-offs do not carry
    # it, so it takes no part in comparing two sets of choices.
    adaptive: bool = field(default=False, compare=False)
    # Read a whole NTFS drive from its master file table where that is possible (``core/mft_scan.py``);
    # like ``adaptive`` it is this machine's own choice and takes no part in comparisons.
    mft: bool = field(default=False, compare=False)
    # Direct subfolders of the scanned folder that are listed but not read, as ``(name, device, file
    # number)``: Follow changes reads one changed folder's own entries again and keeps what it already
    # holds below them (``core/refresh.py``). A listing of one folder, not a choice: never compared.
    keep: frozenset[tuple[str, int, int]] = field(default=frozenset(), compare=False)


@dataclass(frozen=True, slots=True)
class ScanProgress:
    """A snapshot of a running scan, for progress displays."""

    files: int
    folders: int
    size: int
    current: str


TABLE_READER, NATIVE_READER, PYTHON_READER = "table", "native", "python"
# Why a Windows scan read its folders in Python although the native reader is faster (``ScanResult.slow_reason``):
# the scan's own choices need it, mount points or allocation rules it does not cover, or the scan's drive
# identifies files differently from the reader's check. A missing or refused module is a ``native_scan`` status.
SLOW_OPTIONS, SLOW_LAYOUT, SLOW_VOLUME = "options", "layout", "volume"


@dataclass(slots=True)
class ScanResult:
    """A finished tree, coverage and duration."""

    root: Node
    errors: list[tuple[str, str]] = field(default_factory=list)
    elapsed: float = 0.0
    warnings: list[str] = field(default_factory=list)
    hard_links: HardLinkAccounting | None = None
    # How folders were read: ``TABLE_READER`` (the NTFS file table), ``NATIVE_READER`` or ``PYTHON_READER``;
    # with the Python reader on Windows, ``slow_reason`` says why the faster ones were not used.
    reader: str = PYTHON_READER
    slow_reason: str = ""
    slow_detail: str = ""


ProgressCallback = Callable[[ScanProgress], None]
RootCallback = Callable[[Node], None]


@dataclass(slots=True)
class ScanFocus:
    """Latest selection for one scan. Only exact nodes already awaiting a read can be promoted."""

    folder: Node | None = None

    def take(self, pending: dict[Node, _Task]) -> tuple[Node, _Task]:
        """Use the queued path and identity, falling back to depth-first order."""
        preferred = self.folder
        if preferred is not None and preferred in pending:
            return preferred, pending.pop(preferred)
        return pending.popitem()


def _drain(rows: Iterable[_Entry]) -> Iterator[_Entry]:
    """Yield the rows of one listing, releasing each as soon as it is taken (a list ends empty).

    A wide folder's raw rows (a tuple and a name per entry) otherwise all stay alive until its last
    entry is built; four readers of 10,000-entry folders held several MiB of them at once. Only a list
    the reader made for this call is emptied; anything else is read as it is.
    """
    if not isinstance(rows, list):
        yield from rows
        return
    rows.reverse()
    take = rows.pop
    while rows:
        yield take()


_SMALL_INT = 256  # CPython keeps one object for each int up to this; nothing to share below it


class _SharedValues:
    """Equal immutable values of one reader's entries kept as one object; bounded, for one scan only.

    Every file keeps its own ``modified`` float, and its own ``size`` and ``allocated`` int above the
    small-int cache, even when another entry already holds an equal one. Basenames repeat across project
    layouts, and modification times repeat whenever files are written in bulk (20,000 files written in a
    row on Windows here: 7,811 distinct times). Times are shared within each folder; a names or amounts
    pool that has reached ``limit`` keys (amounts: twice that, a size and an allocation per entry) starts
    over before the next folder, so none holds more than twice its limit. A
    value is only replaced by an equal object of the same type (``0.0`` and ``-0.0`` compare equal, so a
    zero time is left as it is); nothing about an entry changes, and its snapshot is never touched.
    Measurements are in ``docs/updates`` U-20261217-97.
    """

    __slots__ = ("_amounts", "_names", "_times", "limit")

    def __init__(self, limit: int) -> None:
        self.limit = max(1, limit)
        self._names: dict[str, str] = {}
        self._times: dict[float, float] = {}
        self._amounts: dict[int, int] = {}

    def start(self) -> None:
        """Before a folder: start a full pool over (one folder of at most ``limit`` entries can then add at
        most ``limit`` names and times and ``2 * limit`` amounts); times are shared within a folder only,
        since they repeat within a folder written at once and rarely across folders."""
        if len(self._names) >= self.limit:
            self._names.clear()
        if len(self._amounts) >= 2 * self.limit:
            self._amounts.clear()
        self._times.clear()

    def rows(self, rows: list[native_scan.Row]) -> Iterator[native_scan.Row]:
        """``_drain`` for a native listing, sharing each row's name and time as it is taken.

        The reader makes a new name and time per row; sharing them here, before the next row, frees a
        duplicate at once instead of keeping a folder's worth alive until the folder is done. A listing
        wider than ``limit`` is drained without sharing, so the pools stay bounded.
        """
        if len(rows) > self.limit:
            yield from _drain(rows)
            return
        self.start()
        name_of, time_of = self._names.setdefault, self._times.setdefault
        rows.reverse()
        take = rows.pop
        while rows:
            name, kind, length, modified, snapshot, attributes = take()
            if type(modified) is float and modified:
                modified = time_of(modified, modified)
            yield name_of(name, name), kind, length, modified, snapshot, attributes

    def share(self, children: list[Node] | tuple[()], *, names_and_times: bool = True) -> None:
        """Point equal amounts (and, unless ``rows`` already did, names and times) of ``children``, at most
        ``limit`` entries, at one object each."""
        if not children:
            return
        if names_and_times:
            self.start()
        name_of, time_of, amount_of = self._names.setdefault, self._times.setdefault, self._amounts.setdefault
        for child in children:
            if names_and_times:
                child.name = name_of(child.name, child.name)
                modified = child.modified
                if type(modified) is float and modified:
                    child.modified = time_of(modified, modified)
            size = child.size
            if type(size) is int and size > _SMALL_INT:
                child.size = amount_of(size, size)
            allocated = child.allocated
            if type(allocated) is int and allocated > _SMALL_INT:
                child.allocated = amount_of(allocated, allocated)


@dataclass(slots=True)
class _FolderRead:
    """What reading one folder found."""

    subfolders: list[tuple[Node, str]] = field(default_factory=list)
    files: int = 0
    size: int = 0
    allocated: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)
    cancel: threading.Event | None = None
    interrupted: bool = False
    shared: _SharedValues | None = None  # the reading worker's pool, when it has one
    pooled: bool = False  # names and times were shared while the rows were read

    def entries(self, source: Iterable[_Entry]) -> Iterator[_Entry]:
        """Keep small in-flight folders intact and stop larger reads at a batch boundary."""
        if self.cancel is None:
            yield from source
            return
        for index, entry in enumerate(source):
            if index and index % _CANCEL_BATCH == 0 and self.cancel.is_set():
                self.interrupted = True
                return
            yield entry


def scan(path: str | os.PathLike[str], *, options: ScanOptions | None = None,  # noqa: PLR0913
         progress: ProgressCallback | None = None, cancel: threading.Event | None = None,
         progress_interval: float = 0.1, on_root: RootCallback | None = None,
         pause: threading.Event | None = None, focus: ScanFocus | None = None) -> ScanResult:
    """Scan the folder at ``path`` and return its tree.

    ``on_root`` is called once with the (still empty) root before any folder is
    read, for showing the tree while it grows. ``progress`` is called about
    every ``progress_interval`` seconds (and once at the end). Both run on the
    calling thread. Cancellation is cooperative and cannot interrupt a blocked system call.
    While ``pause`` is set, workers take no new folders; in-flight folder reads finish.
    Clearing it resumes within 0.1 seconds. Cancellation works while paused.
    Windows native directory entries use ordinary no-follow path stat even with a cached file ID,
    so full snapshot attributes do not depend on the enumeration API. Audited adapters retain their
    already verified metadata; other platforms keep cached stat with missing-identity fallback.

    :raises NotADirectoryError: when ``path`` is not an existing folder
    :raises ScanCancelledError: when ``cancel`` is set; ``partial`` holds what was read
    :raises OSError: when Linux mount boundaries are unknown or change during scanning
    """
    root_path = os.path.abspath(os.fspath(path))
    access = read_path(root_path)
    if not os.path.isdir(access):
        raise NotADirectoryError(root_path)
    options = options or ScanOptions()
    started = time.monotonic()
    root = Node(name=root_path, is_dir=True, children=[], error=NOT_SCANNED)
    root.snapshot = stat_snapshot(access)
    if unpack_snapshot(root.snapshot).is_link:
        raise NotADirectoryError("scan roots must not be links or junctions")
    if on_root is not None:
        on_root(root)
    crawler = _Crawler(root, root_path, options, cancel, pause, focus)
    try:
        crawler.run(progress, cancel, progress_interval)
    except ScanCancelledError:
        for folder, _ in crawler.unread():
            folder.error = NOT_SCANNED
        _add_up(crawler.folders)
        accounting = account_hard_links(root) if options.count_hard_links else None
        raise ScanCancelledError(crawler.result(root, time.monotonic() - started, accounting)) from None
    _add_up(crawler.folders)
    accounting = account_hard_links(root, cancel=cancel) if options.count_hard_links else None
    if cancel is not None and cancel.is_set():
        raise ScanCancelledError(crawler.result(root, time.monotonic() - started, accounting))
    if progress is not None:
        progress(crawler.snapshot())
    crawler.verify_mounts()
    return crawler.result(root, time.monotonic() - started, accounting)


def list_folders(root: Node, wanted: list[tuple[str, frozenset[tuple[str, int, int]]]], options: ScanOptions,
                 cancel: threading.Event | None = None, pause: threading.Event | None = None
                 ) -> tuple[list[Node | None], list[tuple[str, str]]]:
    """List many folders of the scanned ``root`` again in one pass: a fresh ``Node`` each, and what could not be read.

    Every folder is named with the subfolders its listing keeps unread (marked ``KEPT``, see
    ``core/refresh.py``); one that is no longer an ordinary folder gives None. ``scan`` with ``keep`` does
    the same for one folder, but looks up the drive's rules each time: 6.4 ms per folder against 0.2 ms
    here (measured 2026-12-23, 600 folders).

    :raises ScanCancelledError: when ``cancel`` is set
    :raises OSError: when the mount boundaries changed meanwhile
    """
    options = replace(options, mft=False, count_hard_links=False, keep=frozenset())
    listings: list[tuple[Node, str, frozenset[tuple[str, int, int]]]] = []
    found: list[Node | None] = []
    for path, keep in wanted:
        try:
            snapshot = stat_snapshot(read_path(path))
        except OSError:
            found.append(None)
            continue
        info = unpack_snapshot(snapshot)
        if not info.is_dir or info.is_link:
            found.append(None)
            continue
        node = Node(name=path, is_dir=True, children=[], error=NOT_SCANNED, snapshot=snapshot)
        found.append(node)
        listings.append((node, path, keep))
    if not listings:
        return found, []
    crawler = _Crawler(root, cast(str, root.path), options, cancel, pause)
    crawler.start_with(listings)
    crawler.run(None, cancel, 0.1)
    _add_up(crawler.folders)
    crawler.verify_mounts()
    return found, crawler.errors


class _Crawler:
    """Worker threads sharing one stack of folders still to read."""

    def __init__(self, root: Node, root_path: str, options: ScanOptions,
                 cancel: threading.Event | None = None, pause: threading.Event | None = None,
                 focus: ScanFocus | None = None) -> None:
        self._options = options
        self._mounts = MountSurvey(root_path, cast(bytes, root.snapshot), mount_points())
        access = read_path(root_path)
        self._allocation = (allocation_for(access, exact_windows=True) if options.exact_windows_allocation
                            else allocation_for(access))
        self._excluded = exclusion_test(options.exclude)
        self._native, slow = _native_reader(options, self._allocation, self._mounts, access)
        self._table = _table_for(options, self._allocation, self._mounts, root_path)
        self.reader = (TABLE_READER if self._table is not None else NATIVE_READER if self._native is not None
                       else PYTHON_READER)
        self.slow_reason, self.slow_detail = slow if self.reader == PYTHON_READER else ("", "")
        self._cancel = cancel
        self._pause = pause
        self.focus = focus or ScanFocus()
        self._pending = {root: root_path}
        self._keep = {root: options.keep} if options.keep else {}
        self._busy = 0
        self._threads = max(1, options.workers)
        self._governor = None
        if options.adaptive and self._table is None and not (cancel and cancel.is_set()):
            device = unpack_snapshot(cast(bytes, root.snapshot)).device
            kind = storage_kind(root_path, device=device)
            self._threads = min(self._threads, _DEVICE_LIMITS.get(kind, self._threads))
            self._governor = WorkerGovernor(self._threads)
        self._limit = self._threads if self._governor is None else self._governor.limit
        self._stopped = False
        self._failure: BaseException | None = None
        self._condition = threading.Condition()
        self._done = threading.Event()
        self._current = root_path
        self.folders: list[Node] = [root]  # every folder after its parent
        self.errors: list[tuple[str, str]] = []
        self.warnings: list[str] = []
        self.files = 0
        self.size = 0

    @property
    def options(self) -> ScanOptions:
        """What this scan includes."""
        return self._options

    def result(self, root: Node, elapsed: float, accounting: HardLinkAccounting | None) -> ScanResult:
        """The scan's result so far, with how its folders were read."""
        return ScanResult(root, self.errors, elapsed, sorted(set(self.warnings)), accounting,
                          self.reader, self.slow_reason, self.slow_detail)

    @property
    def allocation(self) -> Allocation:
        """The rule for the space a file takes."""
        return self._allocation

    @property
    def excluded(self) -> Excluded | None:
        """The exclusion test, or None without exclusions."""
        return self._excluded

    def took(self, folder: Node, path: str, read: _FolderRead) -> None:
        """Count what reading ``folder`` found, like ``_finish`` without a queue to feed."""
        with self._condition:
            self.folders.extend(node for node, _ in read.subfolders)
            self.files += read.files
            self.size += read.size
            self.errors.extend(read.errors)
            self._current = path
            _add_to_ancestors(folder, read)

    def verify_mounts(self) -> None:
        """Recheck scope after workers and final aggregation, before publishing a complete scan."""
        self._mounts.verify(mount_points())

    def start_with(self, listings: list[tuple[Node, str, frozenset[tuple[str, int, int]]]]) -> None:
        """Read these folders instead of the root, each keeping the subfolders named (before ``run``)."""
        self._pending = {node: path for node, path, _keep in listings}
        self._keep = {node: keep for node, _path, keep in listings}
        self.folders = [node for node, _path, _keep in listings]

    def unread(self) -> list[tuple[Node, str]]:
        """The folders still waiting to be read (after ``run`` has returned or raised)."""
        with self._condition:
            return list(self._pending.items())

    def snapshot(self) -> ScanProgress:
        """The counts so far."""
        with self._condition:
            return ScanProgress(self.files, len(self.folders) - 1, self.size, self._current)

    def run(self, progress: ProgressCallback | None, cancel: threading.Event | None,
            interval: float) -> None:
        """Read every folder, reporting progress and watching ``cancel`` from this thread.

        The workers watch ``cancel`` too and take no new folder once it is set,
        and check it between batches of entries inside larger folders.
        """
        if cancel is not None and cancel.is_set():
            raise ScanCancelledError
        if self._table is not None:
            self._walk_table(progress, cancel, interval)
            return
        threads = [threading.Thread(target=self._work, name=f"file-tree-scan-{number}", daemon=True)
                   for number in range(self._threads)]
        started: list[threading.Thread] = []
        try:
            for thread in threads:
                thread.start()
                started.append(thread)
            while not self._done.wait(interval):
                if cancel is not None and cancel.is_set():
                    break
                if self._governor is not None:
                    self._allow(self._governor.update())
                if progress is not None:
                    progress(self.snapshot())
        except BaseException as error:  # noqa: BLE001 - stop and join owned threads, then re-raise the first failure
            self._fail(error)
        finally:
            self._stop()
            for thread in started:
                thread.join()
        if self._failure is not None:
            raise self._failure
        if cancel is not None and cancel.is_set():
            raise ScanCancelledError

    def _walk_table(self, progress: ProgressCallback | None, cancel: threading.Event | None,
                    interval: float) -> None:
        """Build the tree from the file table on this thread: nothing is waited for, so threads would only
        take turns at the interpreter lock."""
        walk = _TableWalk(self, self._table)
        try:
            with background_priority(self._options.gentle) as warnings:
                walk.run(progress, cancel, self._pause, interval)
        finally:
            self._pending = dict(walk.unread())
        self.warnings.extend(warnings)
        if cancel is not None and cancel.is_set():
            raise ScanCancelledError

    def _allow(self, limit: int) -> None:
        """Let at most ``limit`` threads read folders from now on; reads under way finish."""
        with self._condition:
            if limit != self._limit:
                self._limit = max(1, limit)
                self._condition.notify_all()

    def _stop(self) -> None:
        with self._condition:
            self._stopped = True
            self._condition.notify_all()
        self._done.set()

    def _work(self) -> None:
        try:
            with background_priority(self._options.gentle) as warnings:
                self._read_all()
            with self._condition:
                self.warnings.extend(warnings)
        except BaseException as error:  # noqa: BLE001 - re-raised on the calling thread after joining
            self._fail(error)

    def _fail(self, error: BaseException) -> None:
        with self._condition:
            if self._failure is None:
                self._failure = error
            self._stop()

    def _read_all(self) -> None:
        limit = min(_NAMES_PER_WORKER, _NAME_BUDGET // self._threads)
        shared = _SharedValues(limit)
        # This worker's own pool travels with its copy of the native reader (the reader is shared).
        native = None if self._native is None else replace(self._native, shared=shared)
        while (task := self._take()) is not None:
            try:
                give_way()
                extra = {} if native is None and self._cancel is None else {"native": native, "cancel": self._cancel}
                read = _read_folder(task[0], task[1], self._options, self._allocation, self._excluded, self._mounts,
                                    **extra)
                # Equal immutable values (basenames, times, amounts) share one object. A wider listing
                # than the pool should not delay cancellation or flush it.
                children = task[0].children
                if len(children) <= limit and not read.interrupted:
                    shared.share(children, names_and_times=not read.pooled)
                self._finish(task[0], task[1], read)
                del read  # drop a wide folder's work list before blocking on the next directory
            except BaseException as error:  # noqa: BLE001 - handed to the calling thread, which re-raises it
                self._fail(error)
                return
            finally:
                with self._condition:
                    self._busy -= 1
                    self._condition.notify_all()

    def _take(self) -> tuple[Node, str] | None:
        """The next folder to read, or None once there is nothing left anywhere."""
        with self._condition:
            while not self._stopped and not (self._cancel is not None and self._cancel.is_set()):
                if not self._pending and not self._busy:
                    break
                if ((self._pause is None or not self._pause.is_set()) and self._pending
                        and self._busy < self._limit):
                    break
                self._condition.wait(0.1)
            cancelled = self._cancel is not None and self._cancel.is_set()
            if self._stopped or cancelled or not self._pending:
                self._condition.notify_all()
                self._done.set()
                return None
            self._busy += 1
            return self.focus.take(self._pending)

    def _finish(self, folder: Node, path: str, read: _FolderRead) -> None:
        subfolders = read.subfolders
        if folder.parent is None and (keep := self._keep.get(folder)):
            subfolders = _unkept(subfolders, keep)
        with self._condition:
            self._pending.update(subfolders)
            self.folders.extend(node for node, _ in subfolders)
            self.files += read.files
            self.size += read.size
            self.errors.extend(read.errors)
            self._current = path
            _add_to_ancestors(folder, read)


def _unkept(subfolders: list[tuple[Node, str]], keep: frozenset[tuple[str, int, int]]) -> list[tuple[Node, str]]:
    """The subfolders still to read; those ``keep`` names by name and identity are marked ``KEPT`` instead."""
    unread = []
    for child, path in subfolders:
        if child.snapshot is not None and (child.name, *unpack_snapshot(child.snapshot).identity) in keep:
            child.error = KEPT
        else:
            unread.append((child, path))
    return unread


def _add_to_ancestors(folder: Node, read: _FolderRead) -> None:
    """Count what reading ``folder`` found into it and every folder above it (running totals)."""
    subfolders = len(read.subfolders)
    node: Node | None = folder
    while node is not None:
        node.size += read.size
        node.allocated += read.allocated
        node.file_count += read.files
        node.dir_count += subfolders
        node = node.parent


def _read_folder(folder: Node, path: str, options: ScanOptions, allocation: Allocation,  # noqa: PLR0913
                 excluded: Excluded | None = None,
                 boundaries: frozenset[str] | MountSurvey = frozenset(),
                 *, native: _NativeRead | None = None, cancel: threading.Event | None = None) -> _FolderRead:
    """Add ``folder``'s entries as its children and report what was found."""
    read = _FolderRead(cancel=cancel, shared=None if native is None else native.shared)
    reading = _Reading(options, allocation, excluded, boundaries, read)
    try:
        if native is not None:
            _read_native(folder, path, native, reading)
        else:
            access = read_path(path)
            listing_context = (boundaries.listing(access, folder.snapshot) if isinstance(boundaries, MountSurvey)
                               else _path_listing(access))
            with listing_context as entries:
                children = _record_entries(folder, entries, reading, path if access != path else None)
            # Publish only after enumeration and descriptor cleanup both succeeded.
            cast(list[Node], folder.children).extend(children)
    except MountChangedError:
        raise
    except OSError as error:
        if native is None:
            read = _FolderRead()  # discard unpublished counts and queued folders on a broken listing
        folder.error = _describe(error)
        read.errors.append((path, folder.error))
        return read
    if read.interrupted:
        folder.error = PARTIAL_FOLDER
    elif read.errors:
        folder.error = HIDDEN_OMITTED if all(reason == HIDDEN_OMITTED for _, reason in read.errors) else PARTIAL_FOLDER
    else:
        folder.error = None
    return read


@contextmanager
def _path_listing(path: str) -> Iterator[Iterator[os.DirEntry[str]]]:
    with os.scandir(path) as entries:
        yield entries


def _record_entries(folder: Node, listing: Iterator[os.DirEntry[str]], reading: _Reading,
                    display_parent: str | None) -> list[Node]:
    """Keep the user's original path for progress, errors, exclusions and queued children."""
    children: list[Node] = []
    for entry in reading.read.entries(listing):
        path = entry.path if display_parent is None else os.path.join(display_parent, entry.name)
        child = _entry_node(entry, reading.options, reading.read, reading.allocation, reading.excluded, path)
        if child is not None:
            _adopt(folder, child, path, reading.boundaries, reading.read)
            children.append(child)
    return children


def _adopt(folder: Node, child: Node, path: str, boundaries: frozenset[str] | MountSurvey,
           read: _FolderRead) -> None:
    """Give ``child`` its place under ``folder``: mount boundaries are listed and never entered."""
    # Asked once per folder found: without mount points there is nothing to normalise a path for.
    # Measured 2026-11-15 for 126,000 folders, with ``_other_volume`` reading only the device: these
    # two checks took 0.74 s before and 0.17 s now.
    points = boundaries.points if isinstance(boundaries, MountSurvey) else boundaries
    if points and child.is_dir and not child.is_link and boundary_path(path) in points:
        child.is_link = True
        child.error = MOUNT_BOUNDARY
        read.errors.append((path, MOUNT_BOUNDARY))
    elif _other_volume(folder, child):
        child.is_link = True  # a mount boundary is listed, never traversed
        child.error = None
    child.parent = folder
    if child.is_dir and not child.is_link and child.error == NOT_SCANNED:
        read.subfolders.append((child, path))


@dataclass(frozen=True, slots=True)
class _NativeRead:
    """The calibrated native reader and the allocation rule for files without unusual attributes."""

    read: native_scan.Reader
    ordinary: OrdinaryAllocation
    shared: _SharedValues | None = None  # the reading worker's pool of equal values


@dataclass(frozen=True, slots=True)
class _Reading:
    """What reading one folder needs besides the folder itself."""

    options: ScanOptions
    allocation: Allocation
    excluded: Excluded | None
    boundaries: frozenset[str] | MountSurvey
    read: _FolderRead


class _NamedEntry:
    """A listed name for the ``os.lstat`` code: the entries the native reader leaves to Python."""

    __slots__ = ("name", "path", "_listed")

    def __init__(self, name: str, path: str, listed_attributes: int) -> None:
        self.name, self.path, self._listed = name, path, listed_attributes

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        """The entry's metadata, of the entry itself unless ``follow_symlinks``."""
        path = read_path(self.path)
        return os.stat(path) if follow_symlinks else path_metadata(os.lstat(path), self._listed)

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        """Whether it is a folder (or, following links, leads to one)."""
        return stat.S_ISDIR(self.stat(follow_symlinks=follow_symlinks).st_mode)


def _native_reader(options: ScanOptions, allocation: Allocation, boundaries: MountSurvey,
                   root_path: str) -> tuple[_NativeRead | None, tuple[str, str]]:
    """The native reader when this scan's choices leave every entry to the ordinary rules, else why not.

    It was checked against ``os.lstat`` on this interpreter's own files; the scan's first folder is
    compared too, because another volume or file system may identify its files differently. The reason
    is a ``SLOW_*`` code (or a ``native_scan`` status) with a detail; empty where Python is the only way.
    """
    if sys.platform != "win32":
        return None, ("", "")
    if options.windows_owners or options.exact_windows_allocation:
        return None, (SLOW_OPTIONS, "")  # per-file owner and exact allocation queries need the Python path
    ordinary = ordinary_allocation(allocation)
    if not boundaries.plain_listing or ordinary is None:
        return None, (SLOW_LAYOUT, "")
    read = native_scan.reader()
    if read is None:
        return None, native_scan.status()
    if not native_scan.agrees_on(root_path):
        return None, (SLOW_VOLUME, "")
    return _NativeRead(read, ordinary), ("", "")


@dataclass(frozen=True, slots=True)
class _TableRead:
    """A file table and the allocation rule for files without unusual attributes."""

    table: mft_scan.Table
    ordinary: OrdinaryAllocation


def _table_for(options: ScanOptions, allocation: Allocation, boundaries: MountSurvey,
               root_path: str) -> _TableRead | None:
    """The file table to build this scan from, or None to list folders (``core/mft_scan.py``).

    Asked for under the conditions of the native reader, and only without mount points to mark.
    """
    ordinary = ordinary_allocation(allocation)
    if (not options.mft or options.windows_owners or options.exact_windows_allocation or ordinary is None
            or not boundaries.plain_listing or boundaries.points):
        return None
    table = mft_scan.open_table(root_path)
    return None if table is None else _TableRead(table, ordinary)


class _TableWalk:
    """Build a scan's tree from a file table, on the calling thread.

    The crawler's workers, lock and queue exist to overlap waits on the file system; rows that are
    already in memory need none of that. What a folder's rows become is what ``_read_native`` makes of
    them: the same nodes, errors, hidden and excluded entries, and running totals while the tree is
    shown. Measurements are in ``docs/updates`` U-20261115-09.
    """

    def __init__(self, crawler: _Crawler, source: _TableRead) -> None:
        self._crawler, self._table, self._ordinary = crawler, source.table, source.ordinary
        root, root_path = crawler.unread()[0]
        self._stack = {root: (root_path, source.table.root)}
        self._shared = _SharedValues(_NAMES_PER_WORKER)  # one walk on one thread: one worker's pool

    def unread(self) -> list[tuple[Node, str]]:
        """The folders not read yet."""
        return [(folder, path) for folder, (path, _reference) in self._stack.items()]

    def run(self, progress: ProgressCallback | None, cancel: threading.Event | None,
            pause: threading.Event | None, interval: float) -> None:
        """Read every folder of the stack; stop at once when ``cancel`` is set, wait while ``pause`` is."""
        stack, crawler = self._stack, self._crawler
        report = time.monotonic() + interval
        while stack and not (cancel is not None and cancel.is_set()):
            if pause is not None and pause.is_set():
                time.sleep(_PAUSE_STEP)
                continue
            give_way()
            folder, task = crawler.focus.take(stack)
            self._read(folder, *task, cancel)
            if progress is not None and time.monotonic() >= report:
                progress(crawler.snapshot())
                report = time.monotonic() + interval

    def _read(self, folder: Node, path: str, reference: int, cancel: threading.Event | None) -> None:
        crawler, read = self._crawler, _FolderRead(cancel=cancel, shared=self._shared)
        try:
            rows = self._table.rows(reference, crawler.options.file_times)
        except OSError as error:
            folder.error = _describe(error)
            crawler.errors.append((path, folder.error))
            return
        found = self._rows(folder, path if path.endswith(os.sep) else path + os.sep, rows, read)
        del rows  # emptied while read; the list itself goes before the folder's values are shared
        if not read.interrupted and len(folder.children) <= _NAMES_PER_WORKER:
            self._shared.share(folder.children, names_and_times=not read.pooled)
        if read.interrupted:
            folder.error = PARTIAL_FOLDER
        elif read.errors:
            hidden = all(reason == HIDDEN_OMITTED for _, reason in read.errors)
            folder.error = HIDDEN_OMITTED if hidden else PARTIAL_FOLDER
        else:
            folder.error = None
        self._stack.update((child, (name, ref)) for child, name, ref in found)
        crawler.took(folder, path, read)

    def _rows(self, folder: Node, prefix: str, rows: list[native_scan.Row],
              read: _FolderRead) -> list[tuple[Node, str, int]]:
        """Add the rows of ``folder`` as its children; the folders among them that are to be read."""
        excluded, skip_hidden = self._crawler.excluded, not self._crawler.options.include_hidden
        unusual, cluster, shared = self._ordinary.unusual, self._ordinary.cluster, self._ordinary.shared
        shared_count, a_file, a_folder = len(shared), native_scan.KIND_FILE, native_scan.KIND_FOLDER
        append = cast(list[Node], folder.children).append
        found: list[tuple[Node, str, int]] = []
        files = size = allocated = 0
        # This loop runs once per entry of the volume; names are bound outside it for that reason.
        pool = read.shared
        read.pooled = pool is not None and len(rows) <= pool.limit
        listing = pool.rows(rows) if pool is not None and read.pooled else _drain(rows)
        for name, kind, length, modified, snapshot, attributes in read.entries(listing):
            plain = (kind == a_file and not attributes & unusual) or kind == a_folder
            if not plain:
                self._asked(folder, _NamedEntry(name, prefix + name, attributes), read, found)
            elif skip_hidden and (attributes & _FILE_ATTRIBUTE_HIDDEN or name.startswith(".")):
                read.errors.append((prefix + name, HIDDEN_OMITTED))
            elif kind == a_file:
                clusters = -(-length // cluster)
                space = shared[clusters] if clusters < shared_count else clusters * cluster
                files += 1
                size += length
                allocated += space
                append(Node(name, False, length, 1, 0, modified, False, None, space, (), folder, snapshot))
            else:
                skipped = excluded is not None and excluded(name, prefix + name)
                child = Node(name, True, 0, 0, 0, modified, False, EXCLUDED if skipped else NOT_SCANNED, 0, [],
                             folder, snapshot)
                append(child)
                if not skipped:
                    found.append((child, prefix + name, int.from_bytes(snapshot[8:16], "little")))
        read.files += files
        read.size += size
        read.allocated += allocated
        read.subfolders = [(child, child_path) for child, child_path, _reference in found]
        return found

    def _asked(self, folder: Node, entry: _NamedEntry, read: _FolderRead,
               found: list[tuple[Node, str, int]]) -> None:
        """An entry the table leaves to ``os.lstat``: a link, a cloud or packed file, an unusual record."""
        crawler = self._crawler
        child = _entry_node(cast("os.DirEntry[str]", entry), crawler.options, read, crawler.allocation,
                            crawler.excluded)
        if child is None:
            return
        child.parent = folder
        cast(list[Node], folder.children).append(child)
        if child.is_dir and not child.is_link and child.error == NOT_SCANNED:
            try:  # the system now calls it a plain folder: read it from the table by what it is now
                found.append((child, entry.path, mft_scan.folder_reference(read_path(entry.path))))
            except OSError as error:
                child.error = _describe(error)
                read.errors.append((entry.path, child.error))


def _read_native(folder: Node, path: str, native: _NativeRead, reading: _Reading) -> None:
    """``_record_entries`` from one native listing: the same nodes, without an ``os.lstat`` per entry.

    Measured 2026-11-14 on 80,000 small files (warm cache, 8 logical processors, median of three):
    Python reader 2.70 / 2.09 / 2.70 / 3.05 s with 1 / 2 / 4 / 8 threads, native 1.97 / 1.16 / 0.93 / 0.81 s.
    Plain files and folders come packed from the native module, whose snapshot bytes equal
    ``pack_snapshot(os.lstat(path))`` (checked by ``native_scan`` before use). Links, files with
    sparse/compressed/cloud attributes and anything the module could not read go through
    ``_entry_node`` exactly as before.
    """
    options, read = reading.options, reading.read
    rounded, unusual = native.ordinary.rounded, native.ordinary.unusual
    hidden = 0 if options.include_hidden else _FILE_ATTRIBUTE_HIDDEN
    children = cast(list[Node], folder.children)  # folders are always created with a list
    files = size = allocated = 0
    listing = native.read(read_path(path), options.file_times)
    shared = read.shared
    read.pooled = shared is not None and isinstance(listing, list) and len(listing) <= shared.limit
    rows = shared.rows(listing) if read.pooled else _drain(listing)
    for name, kind, length, modified, snapshot, attributes in read.entries(rows):
        if kind == native_scan.KIND_FILE and not attributes & unusual:
            if not options.include_hidden and (attributes & hidden or name.startswith(".")):
                read.errors.append((os.path.join(path, name), HIDDEN_OMITTED))
                continue
            space = rounded(length)
            files += 1
            size += length
            allocated += space
            children.append(Node(name, False, length, 1, 0, modified, False, None, space, (), folder, snapshot))
            continue
        child_path = os.path.join(path, name)
        if kind == native_scan.KIND_FOLDER:
            if not options.include_hidden and (attributes & hidden or name.startswith(".")):
                read.errors.append((child_path, HIDDEN_OMITTED))
                continue
            skipped = reading.excluded is not None and reading.excluded(name, child_path)
            child: Node | None = Node(name, True, modified=modified, error=EXCLUDED if skipped else NOT_SCANNED,
                                      children=[], snapshot=snapshot)
        else:
            child = _entry_node(cast("os.DirEntry[str]", _NamedEntry(name, child_path, attributes)), options, read,
                                reading.allocation, reading.excluded)
        if child is not None:
            _adopt(folder, child, child_path, reading.boundaries, read)
            children.append(child)
    read.files += files
    read.size += size
    read.allocated += allocated


def _other_volume(folder: Node, child: Node) -> bool:
    """Different-device directory mounts must not bring another volume into this scan."""
    return bool(child.is_dir and folder.snapshot is not None and child.snapshot is not None
                and link_identity(folder.snapshot)[0] != link_identity(child.snapshot)[0])


def _entry_node(entry: os.DirEntry[str], options: ScanOptions, read: _FolderRead,
                allocation: Allocation, excluded: Excluded | None = None, path: str | None = None) -> Node | None:
    """The node for one directory entry, or None when it is skipped or unreadable."""
    path = path if path is not None else entry.path
    try:
        info = entry.stat(follow_symlinks=False)
        if not info.st_ino or (os.name == "nt" and isinstance(entry, os.DirEntry)):
            # Windows cached enumeration can omit native attributes even with a valid file ID.
            # Audited adapters already supply checked no-follow metadata; retain that exact result.
            info = path_metadata(os.lstat(read_path(entry.path)), getattr(info, "st_file_attributes", 0))
    except FileNotFoundError:
        return None  # removed while we were scanning
    except OSError as error:
        read.errors.append((path, _describe(error)))
        return None
    if not options.include_hidden and _is_hidden(entry.name, info):
        read.errors.append((path, HIDDEN_OMITTED))
        return None
    snapshot = pack_snapshot(info, file_times=True) if options.file_times else pack_snapshot(info)
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) in _LINK_REPARSE_TAGS:
        return Node(name=entry.name, is_dir=_points_to_folder(entry), modified=info.st_mtime,
                    is_link=True, snapshot=snapshot)
    if stat.S_ISDIR(info.st_mode):
        node = _folder_node(entry.name, path, info.st_mtime, excluded)
        node.snapshot = snapshot
        return node
    allocated = allocation(entry, info)
    read.files += 1
    read.size += info.st_size
    read.allocated += allocated
    return Node(name=entry.name, is_dir=False, size=info.st_size, allocated=allocated, file_count=1,
                modified=info.st_mtime, snapshot=snapshot,
                owner=file_owner(entry.path, info, windows=options.windows_owners))


def _folder_node(name: str, path: str, modified: float, excluded: Excluded | None) -> Node:
    """A folder to read, or, when the exclusions match it, one that is listed but never read."""
    skipped = excluded is not None and excluded(name, path)
    return Node(name=name, is_dir=True, modified=modified,
                error=EXCLUDED if skipped else NOT_SCANNED, children=[])


def _is_hidden(name: str, info: os.stat_result) -> bool:
    return name.startswith(".") or bool(getattr(info, "st_file_attributes", 0) & _FILE_ATTRIBUTE_HIDDEN)


def _points_to_folder(entry: os.DirEntry[str]) -> bool:
    """Whether a link's target is a folder (False when the target is missing or unreadable)."""
    try:
        if sys.platform == "win32":  # ``entry.is_dir`` answers for a junction from the listing, its target gone or not
            return stat.S_ISDIR(os.stat(read_path(entry.path)).st_mode)
        return entry.is_dir(follow_symlinks=True)
    except OSError:
        return False


def _describe(error: OSError) -> str:
    """One of the worded reasons above, or the system's own text for anything else."""
    if getattr(error, "winerror", None) == _WINDOWS_PATH_TOO_LONG:
        return PATH_TOO_LONG
    return _REASON_BY_ERRNO.get(error.errno) or error.strerror or type(error).__name__


def _size_first(node: Node) -> tuple[int, str]:
    return -node.size, node.name.lower()


def _add_up(folders: list[Node]) -> None:
    """Fill in folder totals, deepest folders first, and sort each folder's children largest first.

    ``folders`` must list every folder after its parent. A folder of more than ``PACE_EVERY`` entries
    gives way between pages of them: adding up and sorting the 41,610 entries of one folder in
    the Windows folder took 42 ms in one go, and up to 150 ms with the window waiting on it (U-20261119-07).
    """
    for folder in reversed(folders):
        give_way()
        size = allocated = files = subfolders = 0
        newest = folder.modified
        children = folder.children
        for page in (children,) if len(children) <= PACE_EVERY else _pages(children):
            for child in page:
                size += child.size
                allocated += child.allocated
                files += child.file_count
                if child.is_dir and not child.is_link and child.error != EXCLUDED:
                    subfolders += 1 + child.dir_count
                newest = max(newest, child.modified)
        folder.size = size
        folder.allocated = allocated
        folder.file_count = files
        folder.dir_count = subfolders
        folder.modified = newest
        if isinstance(children, list) and len(children) > PACE_EVERY:
            _sort_size_first(children)
        elif isinstance(children, list) and len(children) > 1:
            children.sort(key=_size_first)


def _pages(children: list[Node]) -> Iterator[list[Node]]:
    """``children`` ``PACE_EVERY`` at a time, giving way before every page but the first."""
    for start in range(0, len(children), PACE_EVERY):
        if start:
            give_way()
        yield children[start:start + PACE_EVERY]


def _sort_size_first(children: list[Node]) -> None:
    """Largest first, by name among equals: a long list's keys are made a page at a time, giving way between."""
    keys: list[tuple[int, str]] = []
    for start in range(0, len(children), PACE_EVERY):
        give_way()
        keys.extend(_size_first(child) for child in children[start:start + PACE_EVERY])
    order = sorted(range(len(children)), key=keys.__getitem__)  # stable, like list.sort
    children[:] = [children[index] for index in order]
