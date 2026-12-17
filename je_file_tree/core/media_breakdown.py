"""Group the same eligible media as the size view, without new file-operation authority."""

from bisect import bisect_right
from collections.abc import Callable, Sequence
from pathlib import PurePath
import threading

from je_file_tree.core.formatting import format_time
from je_file_tree.core.media_distribution import MediaBucket, MediaFile
from je_file_tree.core.media_info import VIDEO
from je_file_tree.core.node import Node

DURATION_LIMITS = (60, 300, 1800, 3600)
VIDEO_FIELDS = ("media_survey_duration", "media_survey_codec")
PHOTO_FIELDS = ("property_camera", "property_taken")
GROUP_FIELDS = ("column_folder", "column_modified", *VIDEO_FIELDS, *PHOTO_FIELDS)
Tags = Callable[[Node], dict[str, str]]


def _value(entry: MediaFile, field: str, tags: Tags | None) -> str | int | None:
    if field == "column_folder":
        return str(PurePath(entry.node.path).parent) if entry.node.path else None
    if field == "column_modified":
        return format_time(entry.node.modified)[:10] or None
    if field == "media_survey_duration":
        return bisect_right(DURATION_LIMITS, entry.duration) if entry.duration > 0 else None
    if field == "media_survey_codec":
        return entry.codec.strip().casefold() or None
    if tags is None or entry.canvas or not entry.resolution:
        return None
    return tags(entry.node).get(field.removeprefix("property_")) or None


def group_media(entries: Sequence[MediaFile], field: str, cancel: threading.Event,
                tags: Tags | None = None, skipped: Callable[[Node], None] | None = None) -> list[MediaBucket] | None:
    """Folders use full direct parent paths. Only photo fields may trigger additional reads."""
    if field not in GROUP_FIELDS:
        raise ValueError("Unknown media grouping")
    groups = {}
    for entry in entries:
        if cancel.is_set():
            return None
        if not entry.included:
            continue
        kind = entry.kind
        if (field in VIDEO_FIELDS and kind != VIDEO) or (field in PHOTO_FIELDS and kind == VIDEO):
            continue
        try:
            value = _value(entry, field, tags)
        except OSError:
            if skipped is not None:
                skipped(entry.node)
            continue
        key = kind, value
        if key not in groups:
            groups[key] = MediaBucket(kind, value)
        groups[key].add(entry)
    return None if cancel.is_set() else list(groups.values())
