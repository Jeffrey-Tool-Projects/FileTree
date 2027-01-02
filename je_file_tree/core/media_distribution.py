"""Read-only picture and video statistics, with the same source guards as previews."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from enum import StrEnum
import heapq
import os
from itertools import islice
import re
import threading
import time
from typing import BinaryIO

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import (
    ArchiveCancelledError, ArchiveError, MetadataReader, SourceChangedError, verified_descriptor,
)
from je_file_tree.core.duplicates import SnapshotChangedError, UnsafeSourceError, _check_snapshot
from je_file_tree.core.media_cache import Header, MediaCache, MediaKey, PARSER_VERSION
from je_file_tree.core.media_info import SUFFIXES, VIDEO, MediaInfo, video_header
from je_file_tree.core.media_readers import MAX_READERS, ReaderGovernor
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way, stopped
from je_file_tree.core.preview import decode
from je_file_tree.core.scan_index import HINT_BATCH
from je_file_tree.core.scan_paths import read_path
from je_file_tree.core.snapshot import link_identity, stable_snapshot, stat_snapshot

_READERS = 4
MAX_FILES = 100_000
MAX_RESOLUTIONS = 1000
SIZE_LIMITS = (1 << 20, 10 << 20, 100 << 20, 1 << 30)
_PICTURES = CATEGORY_EXTENSIONS["images"]
_VIDEOS = CATEGORY_EXTENSIONS["video"] | {".3gp"}
Resolution = tuple[int, int]


class Category(StrEnum):
    SUCCESS = "ok"
    VECTOR = "vector"
    LINK = "links"
    UNKNOWN = "unknown"
    FAILURE = "failure"
    SKIP = "skip"


Progress = Callable[[Counter[Category]], None]


@dataclass(frozen=True, slots=True)
class VectorCanvas:
    width: str
    height: str
    view_box: tuple[float, float, float, float] | None
    pixels: Resolution | None


class UnrecognizedImageError(ValueError):
    """No supported header signature."""


class MalformedImageError(ValueError):
    """Recognized image with invalid metadata."""


class NoVideoTrackError(ValueError):
    """No video stream reported."""


class MissingDimensionsError(ValueError):
    """Stream has no usable dimensions."""


@dataclass(frozen=True, slots=True)
class MediaReaders:
    picture: Callable[[BinaryIO, int, str, threading.Event], Resolution | VectorCanvas | None]
    video: Callable[[BinaryIO, int, threading.Event], Resolution | MediaInfo | None] | None
    cache: MediaCache | None = None
    workers: int = _READERS
    version: int = PARSER_VERSION
    on_total: Callable[[int], None] | None = None
    on_limit: Callable[[int], None] | None = None
    animation: Callable[[BinaryIO, str], bool] | None = None
    quick: bool = False


class PictureHeaderLimitError(ValueError):
    """A picture needs more header data than the current read budget permits."""


class Issue(StrEnum):
    DUPLICATE = "duplicate"
    IDENTITY = "identity"
    CHANGED = "changed"
    OFFLINE = "offline"
    UNSUPPORTED = "unsupported"
    TEXT = "text"
    VECTOR = "vector"
    FFPROBE = "ffprobe"
    DEFERRED = "deferred"
    DENIED = "denied"
    MISSING = "missing"
    IO = "io"
    EMPTY = "empty"
    LIMIT = "limit"
    HEADER = "header"
    TIMEOUT = "timeout"
    UNRECOGNIZED = "unrecognized"
    MALFORMED = "malformed"
    NO_VIDEO = "no_video"
    NO_SIZE = "no_size"


_SKIPS = {Issue.IDENTITY, Issue.CHANGED, Issue.OFFLINE, Issue.TEXT}
_FAILURES = {Issue.DENIED, Issue.MISSING, Issue.IO, Issue.TIMEOUT}


@dataclass(frozen=True, slots=True)
class MediaFile:
    """Only sources that passed both snapshot checks can enter file groups."""

    node: Node
    resolution: Resolution | None = None
    issue: Issue | None = None
    canvas: VectorCanvas | None = None
    counted: Node | None = None
    duration: float = 0.0
    codec: str = ""
    cached: bool = field(default=False, compare=False)
    animated: bool = False
    elapsed_ns: int = field(default=0, compare=False)
    error: str = field(default="", compare=False)  # the original error text of a failed read, when there was one

    @property
    def kind(self) -> str:
        """Return the same category used in bucket aggregation."""
        return "images" if extension_of(self.node.name) in _PICTURES else VIDEO

    @property
    def category(self) -> Category:
        if self.issue is None:
            return Category.SUCCESS
        if self.issue == Issue.VECTOR:
            return Category.VECTOR
        if self.issue == Issue.DUPLICATE:
            return Category.LINK
        if self.issue in _SKIPS:
            return Category.SKIP
        return Category.FAILURE if self.issue in _FAILURES else Category.UNKNOWN

    @property
    def failed(self) -> bool:
        return self.category == Category.FAILURE

    @property
    def retryable(self) -> bool:
        # Unsupported formats and empty files (recorded size 0, which a retry reads again) never change.
        return self.failed or (self.category == Category.UNKNOWN and self.issue not in (Issue.UNSUPPORTED, Issue.EMPTY))

    @property
    def included(self) -> bool:
        return self.category in (Category.SUCCESS, Category.VECTOR, Category.UNKNOWN) or self.issue == Issue.TIMEOUT


@dataclass(slots=True)
class MediaBucket:
    """One media kind grouped by size, resolution or an explicitly selected attribute."""

    kind: str
    value: Resolution | int | Category | str | None
    size: int = 0
    files: list[MediaFile] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.files)

    def add(self, entry: MediaFile) -> None:
        self.files.append(entry)
        self.size += entry.node.size


@dataclass(slots=True)
class FormatReport:
    """Latest observed outcome per file. Verification time includes cache hits and overlapping reads."""

    suffix: str
    files: list[MediaFile] = field(default_factory=list)
    attempts: int = 0
    success: int = 0
    cached: int = 0
    elapsed_ns: int = 0

    def add(self, entry: MediaFile, category: Category) -> None:
        self.files.append(entry)
        if category not in (Category.LINK, Category.SKIP):
            self.attempts += 1
            self.success += category in (Category.SUCCESS, Category.VECTOR)
        self.cached += entry.cached
        self.elapsed_ns += entry.elapsed_ns

    @property
    def rate(self) -> float:
        return self.success / self.attempts if self.attempts else -1.0


@dataclass(frozen=True, slots=True)
class MediaDistribution:
    resolutions: tuple[MediaBucket, ...]
    sizes: tuple[MediaBucket, ...]
    entries: tuple[MediaFile, ...]
    read: int
    skipped: int
    failed: int
    limited: bool
    truncated: bool
    vectors: int = 0
    links: int = 0
    unknown: int = 0
    can_retry: bool = False
    cached: int = field(default=0, compare=False)
    formats: tuple[FormatReport, ...] = field(default=(), compare=False)

    def changed_plan(self) -> MediaChanges:
        """Capture parent references before a shallow refill detaches the old files."""
        folders = dict.fromkeys(e.node.parent for e in self.entries if e.issue == Issue.CHANGED and e.node.parent)
        return MediaChanges(tuple(folders), {(e.node.parent, e.node.name): e for e in self.entries}, self.limited)


@dataclass(frozen=True, slots=True)
class MediaChanges:
    folders: tuple[Node, ...]
    recorded: dict[tuple[Node | None, str], MediaFile]
    limited: bool

    def rebind(self, root: Node, cancel: threading.Event) -> tuple[list[MediaFile], list[tuple[int, Node]]]:
        """Retain observations only for current, identical snapshots in the original survey scope."""
        rows: list[MediaFile] = []
        pending = []
        owners = set()
        aliases = []
        for node in _candidates(root, cancel):
            old = self.recorded.get((node.parent, node.name))
            if old is None:
                continue
            index = len(rows)
            if (old.issue == Issue.CHANGED or not node.snapshot or not old.node.snapshot
                    or stable_snapshot(node.snapshot) != stable_snapshot(old.node.snapshot)):
                rows.append(MediaFile(node))
                pending.append((index, node))
            else:
                rows.append(replace(old, node=node, counted=None))
                if old.resolution or old.canvas:
                    owners.add(_identity(node))
                elif old.issue == Issue.DUPLICATE:
                    aliases.append((index, node))
        pending.extend((index, node) for index, node in aliases if _identity(node) not in owners)
        return rows, pending


def _text_source(stream: BinaryIO, size: int) -> bool:
    """TypeScript source and Qt translations share the MPEG transport stream suffix."""
    prefix = stream.read(min(size, 8192))
    stream.seek(0)
    text = decode(prefix, whole=len(prefix) == size)
    if not text:
        return False
    return bool(re.search(
        r"(?m)^[ \t]*(?:(?:export|import|declare|const|let|var|class|interface|type|function|enum|namespace)\s+"
        r"|//|/\*|<TS\b|<!DOCTYPE TS\b|(?:describe|test|it|require)\s*\()",
        text.removeprefix("\ufeff"),
    ))


def _video(stream: BinaryIO, size: int, suffix: str, readers: MediaReaders,
           cancel: threading.Event) -> Resolution | MediaInfo | None:
    if suffix in SUFFIXES:
        try:
            info = video_header(MetadataReader(stream, cancel), size, suffix)
            if min(info.width, info.height) > 0:
                return info
        except (ValueError, OverflowError, ArchiveError):
            pass
        stream.seek(0)
    return None if readers.quick or readers.video is None else readers.video(stream, size, cancel)


_PROBE_ERRORS = {
    UnrecognizedImageError: Issue.UNRECOGNIZED,
    MalformedImageError: Issue.MALFORMED,
    NoVideoTrackError: Issue.NO_VIDEO,
    MissingDimensionsError: Issue.NO_SIZE,
    PictureHeaderLimitError: Issue.LIMIT,
}


def error_text(error: BaseException) -> str:
    """The exception's type and message as reported (at most 300 characters), for the failure details."""
    message = " ".join(str(error).split())
    return (f"{type(error).__name__}: {message}" if message else type(error).__name__)[:300]


def _probe(stream: BinaryIO, node: Node, readers: MediaReaders, cancel: threading.Event) -> MediaFile:
    # Parser errors still need the post-read snapshot check, even for an unknown resolution.
    suffix = extension_of(node.name)
    if node.size == 0 or suffix == ".ts" and _text_source(stream, node.size):
        return MediaFile(node, issue=Issue.EMPTY if node.size == 0 else Issue.TEXT)
    try:
        if suffix in _PICTURES:
            size = readers.picture(stream, node.size, suffix, cancel)
            if isinstance(size, VectorCanvas):
                return MediaFile(node, size.pixels, Issue.VECTOR, size)
            missing = Issue.UNSUPPORTED
        else:
            size = _video(stream, node.size, suffix, readers, cancel)
            if isinstance(size, MediaInfo):
                if min(size.width, size.height) <= 0:
                    raise MissingDimensionsError
                duration = size.duration if 0 < size.duration <= 30 * 86400 else 0.0
                return MediaFile(node, (size.width, size.height), duration=duration, codec=size.codec)
            missing = Issue.DEFERRED if readers.quick else Issue.FFPROBE
        if size is not None and min(size) <= 0:
            raise ValueError("Invalid dimensions")
        animated = bool(size and readers.animation and suffix in _PICTURES and readers.animation(stream, suffix))
        return MediaFile(node, size, issue=missing if size is None else None, animated=animated)
    except TimeoutError as exc:
        if suffix in _PICTURES:
            raise
        return MediaFile(node, issue=Issue.TIMEOUT, error=error_text(exc))
    except (ValueError, OverflowError) as exc:
        fallback = Issue.MALFORMED if suffix in _PICTURES else Issue.HEADER
        return MediaFile(node, issue=_PROBE_ERRORS.get(type(exc), fallback), error=error_text(exc))


def _measure(job: _Job, readers: MediaReaders, cancel: threading.Event, started_ns: int = 0) -> MediaFile:
    node, stored = job.node, job.hint
    if stopped(cancel):
        raise ArchiveCancelledError
    try:
        cache = readers.cache
        if job.snapshot != node.snapshot or job.name != node.name:
            raise SourceChangedError("Media changed after header lookup")
        if stored is not None:
            # A cache hit reads no bytes: the same no-follow path check verified_descriptor starts with
            # (recorded identity, regular file, not kept online) proves it unchanged without opening it.
            _check_snapshot(node, stat_snapshot(read_path(node.path)))
            entry = MediaFile(node, stored.resolution, stored.issue, stored.canvas, duration=stored.duration,
                              codec=stored.codec, cached=True, animated=stored.animated,
                              elapsed_ns=max(1, time.perf_counter_ns() - started_ns) if started_ns else 0)
        else:
            with verified_descriptor(node) as descriptor, os.fdopen(descriptor, "rb", closefd=False) as stream:
                entry = _probe(stream, node, readers, cancel)
        if job.snapshot != node.snapshot or job.name != node.name:
            raise SourceChangedError("Media changed before cache publication")
        if (cache is not None and job.key is not None and not cancel.is_set()
                and entry.issue not in (Issue.TIMEOUT, Issue.FFPROBE, Issue.DEFERRED)):
            header = stored or Header(entry.resolution, entry.issue, entry.canvas, entry.duration,
                                      entry.codec, entry.animated)
            cache.store_key(job.key, header, persist=not entry.cached)
        return entry
    except (SnapshotChangedError, SourceChangedError) as exc:
        return MediaFile(node, issue=Issue.CHANGED, error=error_text(exc))
    except (UnsafeSourceError, ArchiveError) as exc:
        return MediaFile(node, issue=Issue.OFFLINE, error=error_text(exc))
    except PermissionError as exc:
        return MediaFile(node, issue=Issue.DENIED, error=error_text(exc))
    except FileNotFoundError as exc:
        return MediaFile(node, issue=Issue.MISSING, error=error_text(exc))
    except OSError as exc:
        return MediaFile(node, issue=Issue.IO, error=error_text(exc))


def _candidates(root: Node, cancel: threading.Event) -> Iterator[Node]:
    for node in root.iter_nodes():
        if stopped(cancel):
            return
        if node.is_dir:
            give_way()
        elif not node.is_link:
            suffix = extension_of(node.name)
            if suffix in _PICTURES or suffix in _VIDEOS:
                yield node


def _identity(node: Node) -> tuple[int, int]:
    return _snapshot_identity(node.snapshot)


def _snapshot_identity(snapshot: bytes | None) -> tuple[int, int]:
    if not snapshot:
        return 0, 0
    device, inode, _ = link_identity(snapshot)
    return device, int.from_bytes(inode, "little")


def _group(entries: list[MediaFile], known: dict[tuple[int, int], Node], limited: bool,
           cancel: threading.Event) -> MediaDistribution | None:
    resolutions: dict[tuple[str, Resolution | Category | None], MediaBucket] = {}
    sizes: dict[tuple[str, int], MediaBucket] = {}
    # Successful paths already own their identities. Prefer a retryable alias over an unsupported
    # suffix before deduplication removes the other paths' diagnostic reasons.
    for entry in entries:
        if cancel.is_set():
            return None
        if entry.included and entry.retryable:
            known.setdefault(_identity(entry.node), entry.node)
    for i, entry in enumerate(entries):
        if cancel.is_set():
            return None
        if not entry.included and entry.issue != Issue.DUPLICATE:
            continue
        node = entry.node
        identity = _identity(node)
        primary = known.setdefault(identity, node)
        if primary is not node:
            entries[i] = MediaFile(node, issue=Issue.DUPLICATE, counted=primary,
                                   elapsed_ns=entry.elapsed_ns, cached=entry.cached)
            continue
        kind = entry.kind
        band = bisect_right(SIZE_LIMITS, node.size)
        key = kind, Category.VECTOR if entry.canvas else entry.resolution
        if key not in resolutions:
            resolutions[key] = MediaBucket(*key)
        if (kind, band) not in sizes:
            sizes[kind, band] = MediaBucket(kind, band)
        resolutions[key].add(entry)
        sizes[kind, band].add(entry)
    unknown = [row for row in resolutions.values() if not isinstance(row.value, tuple)]
    ranked = (row for row in resolutions.values() if isinstance(row.value, tuple))
    largest = heapq.nlargest(MAX_RESOLUTIONS, ranked, key=lambda row: row.size)
    counts = Counter()
    formats: dict[str, FormatReport] = {}
    for entry in entries:
        if cancel.is_set():
            return None
        category = entry.category
        counts[category] += 1
        suffix = extension_of(entry.node.name)
        if suffix not in formats:
            formats[suffix] = FormatReport(suffix)
        formats[suffix].add(entry, category)
    return MediaDistribution(
        tuple(largest + unknown), tuple(sizes.values()), tuple(entries),
        counts[Category.SUCCESS], counts[Category.SKIP], counts[Category.FAILURE], limited,
        len(resolutions) > len(largest) + len(unknown), counts[Category.VECTOR],
        counts[Category.LINK], counts[Category.UNKNOWN], any(e.retryable for e in entries),
        sum(row.cached for row in formats.values()), tuple(formats.values()),
    )


def _queued(root: Node, readers: MediaReaders, cancel: threading.Event,
            previous: MediaDistribution | None, retry_ids: set[tuple[int, int]]) -> Iterator[tuple[int, Node]]:
    candidates = (enumerate(_candidates(root, cancel)) if previous is None else
                  ((i, entry.node) for i, entry in enumerate(previous.entries) if entry.retryable
                   or (entry.issue == Issue.DUPLICATE and _identity(entry.node) in retry_ids)))
    if readers.on_total is not None:
        queued = list(islice(candidates, MAX_FILES + 1))
        readers.on_total(min(MAX_FILES, len(queued)))
        candidates = iter(queued)
    return candidates


_CACHED_RUN = 32  # cache hits checked per submission (was 8; 256 warm files 9.1 -> 7.9 ms, U-20261217-94)
_INLINE_HIT_SECONDS = 0.0002  # a slower average check sends later hits back to the reader pool


@dataclass(slots=True)
class _Job:
    index: int
    node: Node
    identity: tuple[int, int]
    snapshot: bytes | None
    name: str
    key: MediaKey | None
    hint: Header | None = None


def _job(index: int, node: Node, readers: MediaReaders) -> _Job:
    snapshot, name = node.snapshot, node.name
    key = MediaCache.key(name, snapshot, readers.version) if readers.cache is not None else None
    return _Job(index, node, _snapshot_identity(snapshot), snapshot, name, key)


def _batches(candidates: Iterator[tuple[int, Node]], readers: MediaReaders,
             cancel: threading.Event, retry: bool) -> Iterator[list[_Job]]:
    """Keep cold probes independent. Amortize scheduling only for cached, distinct files."""
    if retry or readers.cache is None:
        for index, node in candidates:
            yield [_job(index, node, readers)]
        return
    while not cancel.is_set() and (rows := list(islice(candidates, HINT_BATCH))):
        jobs = [_job(i, node, readers) for i, node in rows]
        headers = readers.cache.hints_for([job.key for job in jobs])
        batch = []
        seen = set()
        for job, hint in zip(jobs, headers, strict=True):
            header = hint
            if readers.quick and header and header.issue and extension_of(job.name) in _VIDEOS:
                header = None
            job.hint = header
            if batch and (header is None or len(batch) >= _CACHED_RUN or job.identity in seen):
                yield batch
                batch = []
                seen.clear()
            if header is None:
                yield [job]
            else:
                seen.add(job.identity)
                batch.append(job)
        if batch:
            yield batch


class _Survey:
    """Single coordinator owns ordered results and prevents overlapping hard-link probes."""

    def __init__(self, readers: MediaReaders, cancel: threading.Event, progress: Progress | None,
                 entries: list[MediaFile]):
        self.readers, self.cancel, self.progress = readers, cancel, progress
        self.entries = entries
        self.pending: deque[tuple[list[_Job], Future[list[MediaFile]], float]] = deque()
        self.in_flight: set[tuple[int, int]] = set()
        self.successful = {_identity(e.node): e.node for e in self.entries if e.resolution or e.canvas}
        self.counts = Counter()
        self.workers = max(1, min(MAX_READERS, readers.workers))
        self.governor = ReaderGovernor(self.workers) if readers.on_limit else None
        self.inline_hits = True

    def record(self, index: int, entry: MediaFile) -> None:
        self.entries[index] = entry
        if self.progress is not None:
            self.counts[entry.category] += 1
            self.progress(self.counts)

    def collect(self) -> None:
        batch, future, started = self.pending.popleft()
        for job, measured in zip(batch, future.result(), strict=True):
            entry = measured
            self.in_flight.remove(job.identity)
            if job.snapshot != job.node.snapshot or job.name != job.node.name:
                entry = MediaFile(job.node, issue=Issue.CHANGED, elapsed_ns=entry.elapsed_ns)
            if entry.resolution or entry.canvas:
                self.successful[job.identity] = job.node
            self.record(job.index, entry)
        if self.governor and self.readers.on_limit:
            self.readers.on_limit(self.governor.observe(started))

    def _read(self, batch: list[_Job]) -> list[MediaFile]:
        results = []
        for job in batch:
            start = time.perf_counter_ns()
            entry = _measure(job, self.readers, self.cancel, start)
            # A cache hit carries its time already; copying every frozen entry again cost about 2 ms per
            # 256 cached files (U-20261217-94).
            results.append(entry if entry.elapsed_ns else replace(entry, elapsed_ns=time.perf_counter_ns() - start))
        return results

    def submit(self, pool: ThreadPoolExecutor, batch: list[_Job]) -> None:
        work = []
        for job in batch:
            if job.index == len(self.entries):
                self.entries.append(MediaFile(job.node))
            while (len(self.pending) >= (self.governor.limit if self.governor else 2 * self.workers)
                   or job.identity in self.in_flight):
                self.collect()
            if not job.identity[1] or job.identity in self.successful:
                issue = Issue.DUPLICATE if job.identity[1] else Issue.IDENTITY
                self.record(job.index, MediaFile(job.node, issue=issue))
            else:
                self.in_flight.add(job.identity)
                work.append(job)
        if work:
            started = time.monotonic()
            if self.inline_hits and all(job.hint is not None for job in work):
                # Verified cache hits are a no-follow path check each, bound by the interpreter lock on a
                # local drive: handing them to the pool cost more than the checks (U-20261217-94). Run them
                # here, in order, with the same checks. Where a check is slow (a network drive) the pool's
                # parallel checks win, so later hits go back to it.
                begun = time.perf_counter()
                done: Future[list[MediaFile]] = Future()
                done.set_result(self._read(work))
                self.inline_hits = (time.perf_counter() - begun) / len(work) < _INLINE_HIT_SECONDS
                self.pending.append((work, done, started))
            else:
                self.pending.append((work, pool.submit(self._read, work), started))


def media_distribution(root: Node, readers: MediaReaders, cancel: threading.Event, progress: Progress | None = None,
                       *, previous: MediaDistribution | None = None,
                       changes: MediaChanges | None = None) -> MediaDistribution | None:
    """Retry either unresolved sources or refreshed paths. Cancellation publishes no partial results."""
    if changes is not None:
        if previous is not None:
            raise ValueError("Choose one retry scope")
        entries, pending = changes.rebind(root, cancel)
        candidates = iter(pending)
        if readers.on_total is not None:
            readers.on_total(len(pending))
    else:
        entries = [] if previous is None else list(previous.entries)
        retry_ids = {_identity(e.node) for e in entries if e.retryable}
        candidates = _queued(root, readers, cancel, previous, retry_ids)
    survey = _Survey(readers, cancel, progress, entries)
    try:
        with ThreadPoolExecutor(max_workers=survey.workers, thread_name_prefix="media-header") as pool:
            for batch in _batches(islice(candidates, MAX_FILES), readers, cancel, previous is not None):
                if cancel.is_set():
                    return None
                survey.submit(pool, batch)
            while survey.pending and not cancel.is_set():
                survey.collect()
    except ArchiveCancelledError:
        return None
    if cancel.is_set():
        return None
    prior = previous or changes
    limited = prior.limited if prior is not None else next(candidates, None) is not None
    return _group(survey.entries, survey.successful, limited, cancel)
