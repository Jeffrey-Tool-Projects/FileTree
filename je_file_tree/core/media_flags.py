"""Notable properties of a measured picture or video, and a CSV export of every surveyed file.

Flags come only from what the survey already measured (pixels, length, size); nothing is read again.
``8k`` and ``4k`` use the long side, so a portrait 2160 × 3840 video is 4K too. A bit rate is the
file's size over its length, which counts every stream (audio and subtitles included): treat it as an
upper bound of the video bit rate, never an exact codec setting.
"""

from __future__ import annotations

import csv
import os
import threading
from collections.abc import Sequence

from je_file_tree.core.export import _atomic_file, spreadsheet_text
from je_file_tree.core.media_distribution import MediaFile

FLAGS = ("8k", "4k", "portrait", "landscape", "square", "long", "high_bitrate", "large_picture")
_8K, _4K = 7680, 3840  # long side in pixels
LONG_VIDEO = 3600.0  # seconds
# Above these the file is unusually heavy for its kind: about 2.5x a high-quality camera file.
HIGH_BITRATE = {"4k": 100_000_000, "": 40_000_000}  # bits per second, by resolution class
LARGE_PICTURE = 50 << 20  # bytes
_FIELDS = ("path", "kind", "status", "reason", "retryable", "size_bytes", "width", "height", "duration_s",
           "codec", "bitrate_bps", "flags", "error")


def bitrate(entry: MediaFile) -> int | None:
    """Whole-file bits per second of a video with a known length, else None."""
    if entry.kind != "video" or entry.duration <= 0:
        return None
    return round(entry.node.size * 8 / entry.duration)


def media_flags(entry: MediaFile) -> tuple[str, ...]:
    """The ``FLAGS`` that apply, in ``FLAGS`` order; empty when nothing was measured."""
    flags: set[str] = set()
    if entry.resolution is not None:
        width, height = entry.resolution
        side = max(width, height)
        if side >= _8K:
            flags.add("8k")
        elif side >= _4K:
            flags.add("4k")
        if width and height:
            flags.add("portrait" if height > width else "landscape" if width > height else "square")
    if entry.kind == "video" and entry.duration >= LONG_VIDEO:
        flags.add("long")
    rate = bitrate(entry)
    if rate is not None and rate > HIGH_BITRATE["4k" if flags & {"4k", "8k"} else ""]:
        flags.add("high_bitrate")
    if entry.kind == "images" and entry.node.size >= LARGE_PICTURE:
        flags.add("large_picture")
    return tuple(flag for flag in FLAGS if flag in flags)


def export_media(entries: Sequence[MediaFile], target: str | os.PathLike[str], *,
                 cancel: threading.Event | None = None) -> int:
    """Write one CSV row per surveyed file (failures included) to a temporary sibling, then move it into place."""
    with _atomic_file(target, encoding="utf-8-sig", cancel=cancel) as stream:
        writer = csv.writer(stream)
        writer.writerow(_FIELDS)
        for count, entry in enumerate(entries):
            if cancel is not None and count % 1024 == 0 and cancel.is_set():
                break
            width, height = entry.resolution or ("", "")
            rate = bitrate(entry)
            cells = (entry.node.path or entry.node.name, entry.kind, entry.category.value, entry.issue or "",
                     "yes" if entry.retryable else "no", str(entry.node.size), str(width), str(height),
                     f"{entry.duration:.3f}" if entry.duration else "", entry.codec,
                     str(rate) if rate is not None else "", " ".join(media_flags(entry)), entry.error)
            writer.writerow(spreadsheet_text(cell) for cell in cells)
    return len(entries)
