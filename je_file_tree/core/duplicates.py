"""Find files with the same content anywhere in a scanned tree.

Files are compared in three rounds, each only among the files the round before left together:
the same size (no reading), the same hash of the first 64 KB, then the same hash of the whole
file. Hard links (one file under several names) are one file, not duplicates: they take the space
once. Files smaller than ``min_size`` (and always empty ones), links and files that cannot be read
(counted in ``DuplicateResult.skipped``) are left out.

Reading is what costs: on D:\\Codes (766,000 entries, measured 2026-09-26) 619,000 files share a size
with another one, and one thread had not finished reading their heads after ten minutes; from
1 MB up only 1,785 files do. Hence ``DEFAULT_MIN_SIZE``, and files are read by ``workers`` threads
(hashing and reading release the GIL).
"""

from __future__ import annotations

import hashlib
import os
import sys
import threading
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import BinaryIO

from je_file_tree.core.node import Node
from je_file_tree.core.scan_index import ScanIndex, fingerprint
from je_file_tree.core.duplicate_folders import DuplicateFolderGroup, find_duplicate_folders
from je_file_tree.core.pacing import give_way, stopped
from je_file_tree.core.savings import Savings, estimate_savings
from je_file_tree.core.scan_paths import read_path
from je_file_tree.core.snapshot import (
    Snapshot, pack_snapshot, same_file_metadata, stable_snapshot, stat_snapshot, unpack_snapshot,
)

_DIGEST_BYTES = 16
HEAD_BYTES = 64 * 1024
DEFAULT_MIN_SIZE = 1024 * 1024
DEFAULT_WORKERS = 4
_CHUNK_BYTES = 1024 * 1024
_ELSEWHERE = 0x1000 | 0x40000 | 0x400000


@dataclass(frozen=True, slots=True)
class DuplicateGroup:
    """Two or more files with the same content, each ``size`` bytes."""

    size: int
    files: list[Node]
    kept: Node | None = None
    digest: bytes | None = None
    proofs: dict[Node, bytes] = field(default_factory=dict, repr=False)

    @property
    def extra(self) -> int:
        """Logical size of every copy but one; not unique allocation or recoverable space."""
        return self.size * (len(self.files) - 1)


@dataclass(frozen=True, slots=True)
class DuplicateResult:
    """The groups found (the most space taken by extra copies first) and what the search did."""

    groups: list[DuplicateGroup]
    files_read: int
    bytes_read: int
    skipped: int
    folders: list[DuplicateFolderGroup] = field(default_factory=list)
    folders_limited: bool = False

    @property
    def extra(self) -> int:
        """Logical size of all extra copies; not an estimate of free-space recovery."""
        return sum(group.extra for group in self.groups)


@dataclass(frozen=True, slots=True)
class DuplicateTotals:
    """Verified file groups, all copies in them, extra logical bytes and unreadable candidates."""

    groups: int
    copies: int
    extra: int
    skipped: int


@dataclass(frozen=True, slots=True)
class DuplicateSavings:
    """Extra-copy estimates using explicit keepers; groups without a choice remain unknown."""

    total: Savings
    groups: list[Savings]
    issues: list[str | None] = field(default_factory=list)


def estimate_duplicate_savings(groups: list[DuplicateGroup], root: Node, *, limit: int = 1000,
                               cancel: threading.Event | None = None) -> DuplicateSavings | None:
    """Estimate all extra copies and the first ``limit`` groups on a worker, without reading contents.

    Only groups with an explicit valid kept copy contribute measured allocation. Any group awaiting a
    choice makes total recovery unknown. Other hard-link names can keep data allocated; shared extents
    and directory metadata remain unmeasured. A changed scan must discard this result.
    """
    all_extras: list[Node] = []
    by_group: list[Savings] = []
    undecided = False
    for position, group in enumerate(groups):
        give_way()
        if stopped(cancel):
            return None
        chosen = group.kept in group.files
        undecided |= not chosen
        extras = [node for node in group.files if node is not group.kept] if chosen else []
        all_extras.extend(extras)
        if position < limit:
            value = estimate_savings(extras, cancel=cancel, measure_free=False)
            if value is None:
                return None
            if not chosen:
                value = Savings(group.extra, 0, 0, None, value.free_now, True)
            by_group.append(value)
    total = estimate_savings(all_extras, root=root, cancel=cancel)
    if total is not None and undecided:
        total = Savings(sum(group.extra for group in groups), total.allocated, 0, None, total.free_now, True)
    if total is None:
        return None
    return DuplicateSavings(total, [replace(value, free_now=total.free_now) for value in by_group])


@dataclass(frozen=True, slots=True)
class DuplicateProgress:
    """How far a search is: files and bytes read so far, out of those known to need reading."""

    files_read: int
    files_total: int
    bytes_read: int
    bytes_total: int


ProgressCallback = Callable[[DuplicateProgress], None]


class DuplicateSearchCancelledError(Exception):
    """The search was stopped before it finished."""


def find_duplicates(root: Node, *, min_size: int = DEFAULT_MIN_SIZE, workers: int = DEFAULT_WORKERS,
                    progress: ProgressCallback | None = None, index: ScanIndex | None = None,
                    cancel: threading.Event | None = None) -> DuplicateResult:
    """The groups of files with the same content beneath ``root`` (see the module docstring).

    ``progress`` is called (from the reading threads) after every file read; ``cancel`` is checked
    before every file and every 1 MB, and ``DuplicateSearchCancelledError`` is raised once it is set.
    """
    reader = _Reader(progress, cancel, index, workers=workers)
    groups = [DuplicateGroup(files[0].size, files, digest=reader.digests[files[0]],
                             proofs={node: reader.proofs[node] for node in files})
              for files in _equal_files(root, reader, min_size, workers, index, cancel)]
    groups.sort(key=lambda group: (-group.extra, group.files[0].name.lower()))
    folders = find_duplicate_folders(root, groups, cancel=cancel)
    if folders is None:
        raise DuplicateSearchCancelledError
    return DuplicateResult(groups, reader.files_read, reader.bytes_read, reader.skipped, folders)


def summarise_duplicates(root: Node, *, min_size: int = DEFAULT_MIN_SIZE, workers: int = DEFAULT_WORKERS,
                         cancel: threading.Event | None = None) -> DuplicateTotals:
    """Verify the same file groups without retaining proofs, ranking names or comparing folder trees.

    Hard links count once. The extra bytes describe file contents, not recoverable disk space.
    Cancellation raises DuplicateSearchCancelledError before a summary can be returned.
    """
    reader = _Reader(None, cancel, workers=workers, retain_proofs=False)
    groups = copies = extra = 0
    for files in _equal_files(root, reader, min_size, workers, None, cancel):
        if stopped(cancel):
            raise DuplicateSearchCancelledError
        groups += 1
        copies += len(files)
        extra += files[0].size * (len(files) - 1)
    if stopped(cancel):
        raise DuplicateSearchCancelledError
    return DuplicateTotals(groups, copies, extra, reader.skipped)


def _equal_files(root: Node, reader: _Reader, min_size: int, workers: int, index: ScanIndex | None,
                 cancel: threading.Event | None) -> list[list[Node]]:
    same_size = [files for files in _by_size(root, max(min_size, 1), cancel).values() if isinstance(files, list)]
    if index is not None:
        same_size = _candidates(same_size, index, cancel, head=True)
    with ThreadPoolExecutor(max_workers=max(workers, 1), thread_name_prefix="file-tree-duplicates") as pool:
        same_head = reader.round(pool, same_size, whole=False)
        groups = [files for files in same_head if files[0].size <= HEAD_BYTES]
        longer = [files for files in same_head if files[0].size > HEAD_BYTES]
        groups.extend(reader.round(pool, longer, whole=True))
    return groups


def _by_size(root: Node, min_size: int, cancel: threading.Event | None) -> dict[int, Node | list[Node]]:
    # Allocating a separate list for each of 120,000 distinct sizes peaked at 15.9 MB on Windows.
    sizes: dict[int, Node | list[Node]] = {}
    for node in root.iter_nodes():
        if stopped(cancel):
            raise DuplicateSearchCancelledError
        if node.is_dir:
            give_way()
        elif not node.is_link and node.size >= min_size and node.error is None:
            previous = sizes.get(node.size)
            if previous is None:
                sizes[node.size] = node
            elif isinstance(previous, list):
                previous.append(node)
            else:
                sizes[node.size] = [previous, node]
    return sizes


def _digest_key(node: Node, *, head: bool = False) -> bytes:
    prefix = b"head64k/v1/" if head else b"blake2b16/v1/"
    return fingerprint(prefix + stable_snapshot(node.snapshot))


def _candidates(groups, index: ScanIndex, cancel: threading.Event | None, *, head: bool):
    """Skip only known unique files in fully indexed size buckets. Always rehash every proposed match."""
    result = []
    for files in groups:
        hints = []
        for node in files:
            if stopped(cancel):
                raise DuplicateSearchCancelledError
            digest = index.lookup(_digest_key(node, head=head and node.size > HEAD_BYTES)) if node.snapshot else None
            if not digest or len(digest) != _DIGEST_BYTES:
                result.append(files)
                break
            hints.append(digest)
        else:
            counts = Counter(hints)
            matches = [node for node, digest in zip(files, hints, strict=True) if counts[digest] > 1]
            if matches and head and matches[0].size > HEAD_BYTES:
                result.extend(_candidates([matches], index, cancel, head=False))
            elif matches:
                result.append(matches)
    return result


class _Reader:
    """Hashes files on a thread pool, counting what it read."""

    def __init__(self, progress: ProgressCallback | None, cancel: threading.Event | None,
                 index: ScanIndex | None = None, *, workers: int = DEFAULT_WORKERS, retain_proofs: bool = True) -> None:
        self._window = max(1, workers) * 4
        self._retain_proofs = retain_proofs
        self._index = index
        self._progress = progress
        self._cancel = cancel
        self._lock = threading.Lock()
        self.files_read = 0
        self.bytes_read = 0
        self.skipped = 0
        self.digests: dict[Node, bytes] = {}
        self.proofs: dict[Node, bytes] = {}
        self._files_total = 0
        self._bytes_total = 0

    def round(self, pool: ThreadPoolExecutor, groups: list[list[Node]], *, whole: bool) -> list[list[Node]]:
        """Split each group into groups of two or more with the same hash (of the head, or ``whole``)."""
        with self._lock:
            self._files_total += sum(map(len, groups))
            self._bytes_total += sum((files[0].size if whole else min(files[0].size, HEAD_BYTES)) * len(files)
                                     for files in groups if files)
        with closing(self._hashes(pool, groups, whole)) as hashes:
            return _regroup(groups, hashes)

    def _hashes(self, pool: ThreadPoolExecutor, groups: list[list[Node]],
                whole: bool) -> Iterator[tuple[tuple[int, int], bytes] | None]:
        """Bound queued reads while preserving the order used for hard-link deduplication."""
        pending = deque()
        try:
            for files in groups:
                for node in files:
                    self._check()
                    pending.append(pool.submit(self._hash, node, whole))
                    if len(pending) == self._window:
                        yield pending.popleft().result()
            while pending:
                self._check()
                yield pending.popleft().result()
        finally:
            for future in pending:
                future.cancel()

    def _hash(self, node: Node, whole: bool) -> tuple[tuple[int, int], bytes] | None:
        """``(file identity, hash)`` of ``node``'s head or whole content; None when it cannot be read."""
        self._check()
        give_way()
        hasher = hashlib.blake2b(digest_size=_DIGEST_BYTES)
        try:
            path, recorded = node.path, node.snapshot
            access = read_path(path)
            _check_snapshot(node, stat_snapshot(access))
            with open(access, "rb") as stream:
                info = os.fstat(stream.fileno())
                opened = pack_snapshot(info)
                _check_snapshot(node, opened, descriptor=True)
                limit = node.size if whole else min(node.size, HEAD_BYTES)
                read = self._read_into(hasher, stream, limit)
                if read != limit or ((whole or node.size <= HEAD_BYTES) and stream.read(1)):
                    raise OSError("file changed while hashing")
                if pack_snapshot(os.fstat(stream.fileno())) != opened:
                    raise OSError("open-file metadata changed while hashing")
                if path != node.path or recorded != node.snapshot:
                    raise SnapshotChangedError("record changed while hashing")
                _check_snapshot(node, stat_snapshot(access))
        except OSError:
            with self._lock:
                self.skipped += 1
            return None
        if self._index is not None and node.snapshot:
            self._index.put(_digest_key(node, head=read < node.size), hasher.digest())
        with self._lock:
            self.files_read += 1
            self.bytes_read += read
            if self._retain_proofs:
                self.digests[node] = hasher.digest()
                self.proofs[node] = opened
            snapshot = DuplicateProgress(self.files_read, self._files_total, self.bytes_read, self._bytes_total)
        if self._progress is not None:
            self._progress(snapshot)
        return (info.st_dev, info.st_ino), hasher.digest()

    def _read_into(self, hasher: hashlib._Hash, stream: BinaryIO, limit: int) -> int:
        read = 0
        while read < limit:
            chunk = stream.read(min(_CHUNK_BYTES, limit - read))
            if not chunk:
                break
            hasher.update(chunk)
            read += len(chunk)
            self._check()
        return read

    def _check(self) -> None:
        if stopped(self._cancel):
            raise DuplicateSearchCancelledError


class SnapshotChangedError(OSError):
    """The path or handle no longer matches the recorded scan."""


class UnsafeSourceError(OSError):
    """A source is offline, redirected or lacks a stable file identity."""


def _check_snapshot(node: Node, current: bytes, *, descriptor: bool = False) -> Snapshot:
    recorded = node.snapshot
    if recorded is None:
        raise OSError("scan snapshot missing")
    # Handle metadata is compared to itself across the read. Path checks always include ctime.
    if not same_file_metadata(recorded, current, windows_handle=descriptor and sys.platform == "win32"):
        raise SnapshotChangedError("scan snapshot changed")
    snapshot = unpack_snapshot(current)
    if snapshot.is_link or snapshot.is_dir or not snapshot.inode or snapshot.attributes & _ELSEWHERE:
        raise UnsafeSourceError("file cannot be safely hashed")
    return snapshot


def hash_unchanged(node: Node, *, cancel: threading.Event | None = None) -> bytes | None:
    """Hash the full file only while its no-follow scan snapshot and open-file identity remain stable.

    Return None for changed/unreadable/link/cloud entries; cancellation raises the duplicate-search
    cancellation exception. This read-only primitive never hydrates known cloud placeholders.
    """
    found = _Reader(None, cancel)._hash(node, whole=True)
    return found[1] if found is not None else None


def _regroup(groups: list[list[Node]], hashes: Iterable[tuple[tuple[int, int], bytes] | None]) -> list[list[Node]]:
    """The groups split by hash (in the order the files were handed out), each hard-linked file counted once."""
    result: list[list[Node]] = []
    pending = iter(hashes)
    for group in groups:
        by_hash: dict[bytes, list[Node]] = defaultdict(list)
        identities: set[tuple[int, int]] = set()
        for node in group:
            found = next(pending)
            if found is None:
                continue
            identity, digest = found
            if identity[1] and identity in identities:
                continue  # another name of a file already counted
            identities.add(identity)
            by_hash[digest].append(node)
        result.extend(same for same in by_hash.values() if len(same) > 1)
    return result
