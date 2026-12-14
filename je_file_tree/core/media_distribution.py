"""Read-only picture and video statistics, with the same source guards as previews."""

from __future__ import annotations

from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
import heapq
import threading

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import ArchiveCancelledError, MetadataReader, opened
from je_file_tree.core.media_info import SUFFIXES, VIDEO, read_media
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.preview import IMAGE_SUFFIXES, MAX_IMAGE_BYTES
from je_file_tree.core.snapshot import unpack_snapshot

_HEADER_BYTES = 64 << 10
_READERS = 4
MAX_FILES = 100_000
MAX_RESOLUTIONS = 1000
SIZE_LIMITS = (1 << 20, 10 << 20, 100 << 20, 1 << 30)
_PICTURES = CATEGORY_EXTENSIONS["images"]
_VIDEOS = CATEGORY_EXTENSIONS["video"] | {".3gp"}
Dimensions = Callable[[bytes], tuple[int, int]]
Progress = Callable[[int, int], None]


@dataclass(frozen=True, slots=True)
class MediaFile:
    """One successful read shared by the resolution and size groups."""

    node: Node
    resolution: tuple[int, int]


@dataclass(slots=True)
class MediaBucket:
    """One media kind in an exact resolution or a half-open size band."""

    kind: str
    value: tuple[int, int] | int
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
    read: int
    skipped: int
    limited: bool
    truncated: bool


def _dimensions(node: Node, suffix: str, picture: Dimensions, cancel: threading.Event) -> tuple[int, int]:
    if cancel.is_set():
        raise ArchiveCancelledError
    if suffix in IMAGE_SUFFIXES and node.size <= MAX_IMAGE_BYTES:
        with opened(node) as stream:
            header = stream.read(min(_HEADER_BYTES, node.size))
            if len(header) < node.size:
                size = picture(header)
                if min(size) > 0:
                    return size
                # Large metadata blocks can put the dimensions beyond the first read.
                if cancel.is_set():
                    raise ArchiveCancelledError
                header += stream.read(node.size - len(header))
            return picture(header)
    if suffix in _VIDEOS and suffix in SUFFIXES:
        with opened(node) as stream:
            info = read_media(MetadataReader(stream, cancel), node.size, suffix)
        if info.kind == VIDEO:
            return info.width, info.height
    raise ValueError("Unsupported media")


def _candidates(root: Node, cancel: threading.Event) -> Iterator[tuple[Node, str]]:
    for node in root.iter_nodes():
        if cancel.is_set():
            return
        if node.is_dir:
            give_way()
        elif not node.is_link:
            suffix = extension_of(node.name)
            if suffix in _PICTURES or suffix in _VIDEOS:
                yield node, suffix


def media_distribution(root: Node, picture: Dimensions, cancel: threading.Event,
                       progress: Progress | None = None) -> MediaDistribution | None:
    """Aggregate only successfully read, distinct files. Never retain pictures or each file's path."""
    resolutions: dict[tuple[str, tuple[int, int]], MediaBucket] = {}
    sizes: dict[tuple[str, int], MediaBucket] = {}
    identities = set()
    read = skipped = 0
    limited = False
    pending: OrderedDict[tuple[int, int], tuple[Node, str, Future[tuple[int, int]]]] = OrderedDict()

    def collect() -> None:
        nonlocal read, skipped
        identity, (node, suffix, future) = pending.popitem(last=False)
        try:
            resolution = future.result()
            if min(resolution) <= 0:
                raise ValueError("Unknown resolution")
        except (OSError, ValueError, OverflowError):
            skipped += 1
            return
        identities.add(identity)
        read += 1
        kind = "images" if suffix in _PICTURES else VIDEO
        band = bisect_right(SIZE_LIMITS, node.size)
        entry = MediaFile(node, resolution)
        resolutions.setdefault((kind, resolution), MediaBucket(kind, resolution)).add(entry)
        sizes.setdefault((kind, band), MediaBucket(kind, band)).add(entry)

    try:
        with ThreadPoolExecutor(max_workers=_READERS, thread_name_prefix="media-header") as pool:
            for node, suffix in _candidates(root, cancel):
                if read + skipped + len(pending) >= MAX_FILES:
                    limited = True
                    break
                # Keep scan order for ties. Retry a hard link only if its earlier path failed.
                identity = unpack_snapshot(node.snapshot).identity if node.snapshot else None
                while len(pending) >= 2 * _READERS or identity in pending:
                    collect()
                if progress is not None:
                    progress(read, skipped)
                if not identity or not identity[1] or identity in identities:
                    skipped += 1
                    continue
                pending[identity] = node, suffix, pool.submit(_dimensions, node, suffix, picture, cancel)
            while pending and not cancel.is_set():
                collect()
                if progress is not None:
                    progress(read, skipped)
    except ArchiveCancelledError:
        return None
    if cancel.is_set():
        return None
    largest = heapq.nlargest(MAX_RESOLUTIONS, resolutions.values(), key=lambda row: row.size)
    return MediaDistribution(tuple(largest), tuple(sizes.values()), read, skipped, limited,
                             len(resolutions) > MAX_RESOLUTIONS)
