"""Search bounded keyframe samples for review candidates, never exact-content proofs."""

from __future__ import annotations

import io
import threading
from collections.abc import Callable

from PIL import Image

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import ArchiveCancelledError, opened
from je_file_tree.core.media_info import MediaError, read_media
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.similar_photos import (
    MediaQuality, PhotoSearchCancelledError, PhotoSignature, SimilarPhotoResult, check_cancel, group_similar,
)
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.duplicate_video import keyframes
from je_file_tree.photo_reader import detail_score

_MAX_VIDEOS = 10_000
_MAX_ICONS = 1000


def _signature(frames: tuple[Image.Image, ...]) -> int:
    # Pool the sampled images before deriving a 64-bit difference hash, independent of encoding.
    combined = frames[0]
    for count, frame in enumerate(frames[1:], 2):
        combined = Image.blend(combined, frame, 1 / count)
    pixels = combined.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    value = 0
    for row in range(8):
        for col in range(8):
            index = row * 9 + col
            value = (value << 1) | (pixels[index] > pixels[index + 1])
    return value


def _quality(node: Node, frames: tuple[Image.Image, ...]) -> MediaQuality:
    detail = round(sum(detail_score(frame) for frame in frames) / len(frames))
    try:
        with opened(node) as stream:
            info = read_media(stream, node.size, extension_of(node.name), require_duration=False)
    except (OSError, MediaError):
        return MediaQuality(detail=detail, video_seconds=0)
    return MediaQuality(info.width, info.height, int(bool(info.title)) + int(bool(info.artist)), detail,
                        video_seconds=info.duration if 0 < info.duration <= 30 * 86400 else 0)


def _frames(node, cancel):
    try:
        return keyframes(node, cancel)
    except ArchiveCancelledError as error:
        raise PhotoSearchCancelledError from error


def similar_frames(root: Node, minimum: int, distance: int, cancel: threading.Event,
                   progress: Callable[[int, int], None]) -> SimilarPhotoResult:
    """Compare up to three initial keyframes of each recorded video, deduplicating hard links."""
    signatures, identities, thumbnails, quality = [], set(), {}, {}
    skipped, limited = 0, False
    for node in root.iter_files():
        check_cancel(cancel)
        give_way()
        if node.size < minimum or extension_of(node.name) not in CATEGORY_EXTENSIONS["video"]:
            continue
        if len(signatures) + skipped >= _MAX_VIDEOS:
            limited = True
            break
        identity = unpack_snapshot(node.snapshot).identity if node.snapshot else (0, 0)
        if identity[1] and identity in identities:
            continue
        frames = _frames(node, cancel)
        if frames:
            signatures.append(PhotoSignature(node, _signature(frames)))
            identities.add(identity)
            quality[node] = _quality(node, frames)
        else:
            skipped += 1
        progress(len(signatures), skipped)
    groups = group_similar(signatures, distance, cancel=cancel)
    for group in groups:
        for node in group.files:
            if len(thumbnails) >= _MAX_ICONS:
                break
            frames = _frames(node, cancel)
            if frames:
                target = io.BytesIO()
                frames[0].save(target, format="PNG")
                thumbnails[node] = target.getvalue()
    return SimilarPhotoResult(groups, len(signatures), skipped, distance, thumbnails, limited, quality)
