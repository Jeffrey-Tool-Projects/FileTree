"""Media facts for rename templates: pixels, camera and capture date, artist, title and album.

Read on the rename preview worker from a verified descriptor (``archives.opened``), at most 1 MiB of
headers per file; pixels are never decoded. Unknown facts are simply missing, so a template that needs
one marks that entry as an error instead of inventing a name.
"""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime
from io import BytesIO

from PIL import Image

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.archives import opened
from je_file_tree.core.media_info import MediaError, read_media
from je_file_tree.core.node import Node

_PREFIX = 1 << 20
_PICTURES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".avif", ".gif", ".bmp"})
_TIMED = frozenset({".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mp3", ".flac", ".ogg", ".opus", ".wav",
                    ".m4a"})


def media_facts(node: Node) -> dict[str, str]:
    """Whatever of width, height, camera, taken, artist and title the headers state."""
    suffix = extension_of(node.name)
    if suffix not in _PICTURES and suffix not in _TIMED:
        return {}
    try:
        with opened(node) as stream:
            if suffix in _TIMED:
                info = read_media(stream, node.size, suffix, require_duration=False)
                values = {"width": info.width or "", "height": info.height or "", "artist": info.artist,
                          "title": info.title, "album": info.album}
                return {key: str(value) for key, value in values.items() if value}
            data = stream.read(_PREFIX)
    except (OSError, ValueError, MediaError):
        return {}
    return _picture(data)


def _picture(data: bytes) -> dict[str, str]:
    try:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
            exif = image.getexif()
            camera = " ".join(str(exif.get(key) or "").strip() for key in (271, 272)).strip()
            taken = str(exif.get(36867) or exif.get_ifd(34665).get(36867) or "")
    except (OSError, ValueError, TypeError, SyntaxError, IndexError, KeyError, OverflowError,
            Image.DecompressionBombError):
        return {}
    facts = {"width": str(width), "height": str(height), "camera": camera}
    if taken:
        with suppress(ValueError):
            facts["taken"] = datetime.strptime(taken[:19], "%Y:%m:%d %H:%M:%S").strftime("%Y-%m-%d_%H%M%S")
    return {key: value for key, value in facts.items() if value}
