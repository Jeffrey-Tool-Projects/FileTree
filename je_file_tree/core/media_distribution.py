"""Read-only picture and video statistics, with the same source guards as previews."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
import heapq
import threading

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import ArchiveCancelledError, MetadataReader, opened
from je_file_tree.core.media_info import SUFFIXES, VIDEO, read_media
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.preview import IMAGE_SUFFIXES, MAX_IMAGE_BYTES, read_preview
from je_file_tree.core.snapshot import unpack_snapshot

MAX_FILES = 100_000
MAX_RESOLUTIONS = 1000
SIZE_LIMITS = (1 << 20, 10 << 20, 100 << 20, 1 << 30)
_PICTURES = CATEGORY_EXTENSIONS["images"]
_VIDEOS = CATEGORY_EXTENSIONS["video"] | {".3gp"}
Dimensions = Callable[[bytes], tuple[int, int]]
Progress = Callable[[int, int], None]


@dataclass(slots=True)
class MediaBucket:
    """One media kind in an exact resolution or a half-open size band."""

    kind: str
    value: tuple[int, int] | int
    count: int = 0
    size: int = 0

    def add(self, size: int) -> None:
        self.count += 1
        self.size += size


@dataclass(frozen=True, slots=True)
class MediaDistribution:
    resolutions: tuple[MediaBucket, ...]
    sizes: tuple[MediaBucket, ...]
    read: int
    skipped: int
    limited: bool
    truncated: bool


def _dimensions(node: Node, suffix: str, picture: Dimensions, cancel: threading.Event) -> tuple[int, int]:
    if suffix in IMAGE_SUFFIXES and node.size <= MAX_IMAGE_BYTES:
        preview = read_preview(node, {}, cancel)
        if cancel.is_set():
            raise ArchiveCancelledError
        return picture(preview.data)
    if suffix in _VIDEOS and suffix in SUFFIXES:
        with opened(node) as stream:
            info = read_media(MetadataReader(stream, cancel), node.size, suffix)
        if info.kind == VIDEO:
            return info.width, info.height
    raise ValueError("Unsupported media")


def media_distribution(root: Node, picture: Dimensions, cancel: threading.Event,
                       progress: Progress | None = None) -> MediaDistribution | None:
    """Aggregate only successfully read, distinct files. Never retain pictures or each file's path."""
    resolutions: dict[tuple[str, tuple[int, int]], MediaBucket] = {}
    sizes: dict[tuple[str, int], MediaBucket] = {}
    identities = set()
    read = skipped = 0
    limited = False
    for node in root.iter_nodes():
        if cancel.is_set():
            return None
        if node.is_dir:
            give_way()
            continue
        suffix = extension_of(node.name)
        if node.is_link or suffix not in _PICTURES and suffix not in _VIDEOS:
            continue
        if read + skipped >= MAX_FILES:
            limited = True
            break
        if progress is not None:
            progress(read, skipped)
        identity = unpack_snapshot(node.snapshot).identity if node.snapshot else None
        if not identity or not identity[1] or identity in identities:
            skipped += 1
            continue
        try:
            resolution = _dimensions(node, suffix, picture, cancel)
            if min(resolution) <= 0:
                raise ValueError("Unknown resolution")
        except ArchiveCancelledError:
            return None
        except (OSError, ValueError, OverflowError):
            skipped += 1
            continue
        identities.add(identity)
        read += 1
        kind = "images" if suffix in _PICTURES else VIDEO
        band = bisect_right(SIZE_LIMITS, node.size)
        resolutions.setdefault((kind, resolution), MediaBucket(kind, resolution)).add(node.size)
        sizes.setdefault((kind, band), MediaBucket(kind, band)).add(node.size)
    if cancel.is_set():
        return None
    largest = heapq.nlargest(MAX_RESOLUTIONS, resolutions.values(), key=lambda row: row.size)
    return MediaDistribution(tuple(largest), tuple(sizes.values()), read, skipped, limited,
                             len(resolutions) > MAX_RESOLUTIONS)
