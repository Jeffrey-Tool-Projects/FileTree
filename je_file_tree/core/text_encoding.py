"""Allowed local text encodings and signature handling for search and preview readers."""

from __future__ import annotations

import codecs

_CONTROLS = frozenset(range(32)) - {9, 10, 12, 13, 27}
# The same bytes for ``bytes.translate``, which counts them in C: 8 KiB took about 0.6 ms as a generator
# and a few microseconds this way (repeat media reads re-check deferred .ts files, U-20261217-90).
_CONTROL_BYTES = bytes(sorted(_CONTROLS))
_MOST_CONTROLS = .02
_BOMS = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16le"), (codecs.BOM_UTF16_BE, "utf-16be"))


ENCODINGS = ("auto", "utf-8", "utf-16le", "utf-16be", "big5", "cp950", "gb18030",
             "shift-jis", "cp932", "cp949", "cp1252")
_ALIASES = {name.replace("-", ""): name for name in ENCODINGS} | {
    "utf8sig": "utf-8", "sjis": "shift-jis", "windows1252": "cp1252",
}


def content_encoding(value: str) -> str:
    """Validate and normalise a file encoding without loading codecs named by the caller."""
    if isinstance(value, str):
        name = value.strip().lower().replace("_", "").replace("-", "")
        if name in _ALIASES:
            return _ALIASES[name]
    raise ValueError("unsupported file encoding")


def signature(data: bytes) -> str | None:
    """The marked Unicode encoding, including byte order, or None for an unmarked file."""
    return next((name for mark, name in _BOMS if data.startswith(mark)), None)


def marked_encoding(data: bytes) -> str | None:
    """The Unicode encoding ``data`` begins with a mark of, UTF-8 without one, or None when it is not text."""
    code = signature(data)
    encoding = "utf-8" if code is None else "utf-8-sig" if code == "utf-8" else "utf-16"
    if (encoding != "utf-16" and data
            and len(data) - len(data.translate(None, _CONTROL_BYTES)) > _MOST_CONTROLS * len(data)):
        return None
    return encoding


def initial_encoding(block: bytes, preference: str) -> str | None:
    """A signature takes precedence. Only explicitly selected UTF-16 permits unmarked NUL bytes."""
    marked = marked_encoding(block)
    if marked in ("utf-8-sig", "utf-16"):
        return marked
    if preference in ("utf-16le", "utf-16be") and not block.startswith(codecs.BOM_UTF8):
        return preference
    if marked is None or b"\0" in block:
        return None
    return preference


def binary_text(characters: str) -> bool:
    """Check decoded UTF-16 characters rather than treating their high bytes as controls."""
    return "\0" in characters or marked_encoding(characters.encode("utf-8")) is None
