"""Read-only picture and video statistics, with the same source guards as previews."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
import heapq
import re
import threading
from typing import BinaryIO

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import ArchiveCancelledError, ArchiveError, MetadataReader, SourceChangedError, opened
from je_file_tree.core.duplicates import SnapshotChangedError, UnsafeSourceError
from je_file_tree.core.media_info import SUFFIXES, VIDEO, video_dimensions
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.preview import decode
from je_file_tree.core.snapshot import unpack_snapshot

_READERS = 4
MAX_FILES = 100_000
MAX_RESOLUTIONS = 1000
SIZE_LIMITS = (1 << 20, 10 << 20, 100 << 20, 1 << 30)
_PICTURES = CATEGORY_EXTENSIONS["images"]
_VIDEOS = CATEGORY_EXTENSIONS["video"] | {".3gp"}
Resolution = tuple[int, int]
Progress = Callable[[int, int, int], None]


@dataclass(frozen=True, slots=True)
class MediaReaders:
    picture: Callable[[BinaryIO, int, str, threading.Event], Resolution | None]
    video: Callable[[BinaryIO, int, threading.Event], Resolution | None]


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
    DENIED = "denied"
    MISSING = "missing"
    IO = "io"
    EMPTY = "empty"
    LIMIT = "limit"
    HEADER = "header"
    TIMEOUT = "timeout"


_SKIPS = {Issue.DUPLICATE, Issue.IDENTITY, Issue.CHANGED, Issue.OFFLINE, Issue.UNSUPPORTED, Issue.TEXT, Issue.VECTOR}
_UNKNOWN = {Issue.UNSUPPORTED, Issue.VECTOR, Issue.HEADER, Issue.FFPROBE, Issue.TIMEOUT, Issue.EMPTY, Issue.LIMIT}


@dataclass(frozen=True, slots=True)
class MediaFile:
    """One candidate. Only sources that passed both snapshot checks can enter file groups."""

    node: Node
    resolution: Resolution | None = None
    issue: Issue | None = None

    @property
    def failed(self) -> bool:
        return self.issue is not None and self.issue not in _SKIPS

    @property
    def included(self) -> bool:
        return self.resolution is not None or self.issue in _UNKNOWN


@dataclass(slots=True)
class MediaBucket:
    """One media kind in an exact resolution or a half-open size band."""

    kind: str
    value: Resolution | int | None
    size: int = 0
    files: list[MediaFile] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.files)

    def add(self, entry: MediaFile) -> None:
        self.files.append(entry)
        self.size += entry.node.size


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
           cancel: threading.Event) -> Resolution | None:
    if suffix in SUFFIXES:
        try:
            dimensions = video_dimensions(MetadataReader(stream, cancel), size, suffix)
            if min(dimensions) > 0:
                return dimensions
        except (ValueError, OverflowError, ArchiveError):
            pass
        stream.seek(0)
    return readers.video(stream, size, cancel)


def _probe(stream: BinaryIO, node: Node, readers: MediaReaders, cancel: threading.Event) -> MediaFile:
    # Parser errors still need the post-read snapshot check, even for an unknown resolution.
    suffix = extension_of(node.name)
    if node.size == 0:
        return MediaFile(node, issue=Issue.EMPTY)
    if suffix == ".ts" and _text_source(stream, node.size):
        return MediaFile(node, issue=Issue.TEXT)
    try:
        if suffix in _PICTURES:
            size = readers.picture(stream, node.size, suffix, cancel)
            missing = Issue.VECTOR if suffix == ".svg" else Issue.UNSUPPORTED
        else:
            size = _video(stream, node.size, suffix, readers, cancel)
            missing = Issue.FFPROBE
        if size is not None and min(size) <= 0:
            raise ValueError("Invalid dimensions")
        return MediaFile(node, issue=missing) if size is None else MediaFile(node, size)
    except TimeoutError:
        if suffix in _PICTURES:
            raise
        return MediaFile(node, issue=Issue.TIMEOUT)
    except PictureHeaderLimitError:
        return MediaFile(node, issue=Issue.LIMIT)
    except (ValueError, OverflowError):
        pass
    return MediaFile(node, issue=Issue.HEADER)


def _measure(node: Node, readers: MediaReaders, cancel: threading.Event) -> MediaFile:
    if cancel.is_set():
        raise ArchiveCancelledError
    try:
        with opened(node) as stream:
            return _probe(stream, node, readers, cancel)
    except (SnapshotChangedError, SourceChangedError):
        return MediaFile(node, issue=Issue.CHANGED)
    except (UnsafeSourceError, ArchiveError):
        return MediaFile(node, issue=Issue.OFFLINE)
    except PermissionError:
        return MediaFile(node, issue=Issue.DENIED)
    except FileNotFoundError:
        return MediaFile(node, issue=Issue.MISSING)
    except OSError:
        return MediaFile(node, issue=Issue.IO)


def _candidates(root: Node, cancel: threading.Event) -> Iterator[Node]:
    for node in root.iter_nodes():
        if cancel.is_set():
            return
        if node.is_dir:
            give_way()
        elif not node.is_link:
            suffix = extension_of(node.name)
            if suffix in _PICTURES or suffix in _VIDEOS:
                yield node


def _identity(node: Node) -> tuple[int, int]:
    return unpack_snapshot(node.snapshot).identity if node.snapshot else (0, 0)


def _group(entries: list[MediaFile], known: set[tuple[int, int]], limited: bool,
           cancel: threading.Event) -> MediaDistribution | None:
    resolutions: dict[tuple[str, Resolution | None], MediaBucket] = {}
    sizes: dict[tuple[str, int], MediaBucket] = {}
    # A later hard link may have succeeded after the first path failed. Count its bytes only once.
    for i, entry in enumerate(entries):
        if cancel.is_set():
            return None
        if not entry.included:
            continue
        node = entry.node
        if entry.resolution is None:
            identity = _identity(node)
            if identity in known:
                entries[i] = MediaFile(node, issue=Issue.DUPLICATE)
                continue
            known.add(identity)
        kind = "images" if extension_of(node.name) in _PICTURES else VIDEO
        band = bisect_right(SIZE_LIMITS, node.size)
        key = kind, entry.resolution
        resolutions.setdefault(key, MediaBucket(*key)).add(entry)
        sizes.setdefault((kind, band), MediaBucket(kind, band)).add(entry)
    unknown = [row for row in resolutions.values() if row.value is None]
    ranked = (row for row in resolutions.values() if row.value is not None)
    largest = heapq.nlargest(MAX_RESOLUTIONS, ranked, key=lambda row: row.size)
    read = sum(entry.resolution is not None for entry in entries)
    failed = sum(entry.failed for entry in entries)
    return MediaDistribution(tuple(largest + unknown), tuple(sizes.values()), tuple(entries),
                             read, len(entries) - read - failed, failed, limited,
                             len(resolutions) > len(largest) + len(unknown))


def media_distribution(root: Node, readers: MediaReaders, cancel: threading.Event, progress: Progress | None = None,
                       *, previous: MediaDistribution | None = None) -> MediaDistribution | None:
    """Retry only failures from a previous pass, committing no partial results on cancellation."""
    entries = [] if previous is None else list(previous.entries)
    limited = previous is not None and previous.limited
    pending: OrderedDict[tuple[int, int], tuple[int, Future[MediaFile]]] = OrderedDict()
    successful = {_identity(entry.node) for entry in entries if entry.resolution}
    counts = Counter()

    def record(index: int, entry: MediaFile) -> None:
        entries[index] = entry
        if progress is not None:
            counts["read" if entry.resolution else "failed" if entry.failed else "skipped"] += 1
            progress(counts["read"], counts["skipped"], counts["failed"])

    def collect() -> None:
        identity, (index, future) = pending.popitem(last=False)
        entry = future.result()
        if entry.resolution:
            successful.add(identity)
        record(index, entry)

    candidates = (enumerate(_candidates(root, cancel)) if previous is None else
                  ((i, entry.node) for i, entry in enumerate(previous.entries) if entry.failed))
    try:
        with ThreadPoolExecutor(max_workers=_READERS, thread_name_prefix="media-header") as pool:
            for index, node in candidates:
                if cancel.is_set():
                    return None
                if index >= MAX_FILES:
                    limited = True
                    break
                if previous is None:
                    entries.append(MediaFile(node))
                identity = _identity(node)
                while len(pending) >= 2 * _READERS or identity in pending:
                    collect()
                if not identity[1] or identity in successful:
                    record(index, MediaFile(node, issue=Issue.DUPLICATE if identity[1] else Issue.IDENTITY))
                else:
                    pending[identity] = index, pool.submit(_measure, node, readers, cancel)
            while pending and not cancel.is_set():
                collect()
    except ArchiveCancelledError:
        return None
    return None if cancel.is_set() else _group(entries, successful, limited, cancel)
