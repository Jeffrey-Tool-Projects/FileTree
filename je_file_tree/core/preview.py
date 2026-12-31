"""Read the beginning of a recorded file for a preview: bounded, unchanged since the scan, never from the cloud.

The file is opened through the same guard as archive listings: it must still be the scanned regular file, links
and files kept only online are refused, and it is checked again after reading. Nothing is written or run.
"""

from __future__ import annotations

import codecs
import re
import threading
from dataclasses import dataclass

from je_file_tree.core.archives import ArchiveReader, opened, read_archive
from je_file_tree.core.content_search import read_match_window
from je_file_tree.core.node import Node
from je_file_tree.core.text_encoding import binary_text, content_encoding, initial_encoding, signature
from je_file_tree.core.text_encoding import marked_encoding as marked_encoding  # noqa: PLC0414 - public reader API

IMAGE, TEXT, ARCHIVE, BINARY = "image", "text", "archive", "binary"
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico"})
ARCHIVE_SUFFIXES = frozenset({".zip", ".7z", ".rar"})
MAX_IMAGE_BYTES = 32 << 20
TEXT_BYTES = 64 << 10
MAX_LINES = 400
MAX_LINE = 2000
MAX_MEMBERS = 200
_BREAKS = re.compile(r"\r\n|[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]")


class PreviewError(OSError):
    """There is nothing to show for this file."""


@dataclass(frozen=True, slots=True)
class Preview:
    """What was read: text, undecoded picture bytes or member lines, and whether there is more."""

    kind: str
    text: str = ""
    data: bytes = b""
    lines: tuple[tuple[str, int], ...] = ()
    more: bool = False
    signature: str | None = None
    start_line: int = 1


def suffix_of(name: str) -> str:
    """The lower-case last extension of ``name``, with its dot."""
    return "." + name.rsplit(".", 1)[-1].lower() if "." in name.strip(".") else ""


def read_preview(node: Node, readers: dict[str, ArchiveReader], cancel: threading.Event | None = None, *,
                 encoding: str = "utf-8") -> Preview:
    """Read a preview of the regular file ``node`` on a worker; raises OSError when it cannot be shown."""
    requested = content_encoding(encoding)
    suffix = suffix_of(node.name)
    if suffix in readers:
        return _archive(node, readers[suffix], cancel)
    with opened(node) as stream:
        if suffix in IMAGE_SUFFIXES:
            data = stream.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                raise PreviewError("the picture is too large")
            return Preview(IMAGE, data=data)
        data = stream.read(TEXT_BYTES + 1)
    text = decode(data[:TEXT_BYTES], whole=len(data) <= TEXT_BYTES, encoding=requested)
    if text is None:
        return Preview(BINARY, more=len(data) > TEXT_BYTES, signature=signature(data))
    shown, cut = _cut(text)
    return Preview(TEXT, text=shown, more=cut or len(data) > TEXT_BYTES, signature=signature(data))


def normalize_breaks(text: str) -> str:
    """Use one line feed per separator recognized by str.splitlines(), including trailing ones."""
    return _BREAKS.sub("\n", text)


def _span(window: str, term: str) -> tuple[int, int]:
    """Map the first folded occurrence back to complete source characters."""
    folded = window.casefold()
    start = folded.index(term)
    end = start + len(term)
    if len(window) != len(folded):
        offset = 0
        for index, char in enumerate(window):
            following = offset + len(char.casefold())
            if offset <= start < following:
                start = index
            if following >= end:
                end = index + 1
                break
            offset = following
    # Never split a CRLF when the query starts at LF or ends at CR.
    if start and window[start - 1:start + 1] == "\r\n":
        start -= 1
    if window[end - 1:end + 1] == "\r\n":
        end += 1
    return start, end


def read_match_preview(node: Node, term: str, line: int, cancel: threading.Event, *,
                       encoding: str) -> Preview:
    """On demand, verify the search hit and show up to two lines before and after its original text."""
    if not term or len(term) > MAX_LINE or line < 1:
        raise PreviewError("Expected a bounded search term and a positive line number")
    actual, window = read_match_window(node, term, cancel, encoding=encoding, padding=MAX_LINE)
    if actual != line:
        raise PreviewError("The first matching line changed")
    start, end = _span(window, term.casefold())
    before = normalize_breaks(window[max(0, start - MAX_LINE):start])
    after = normalize_breaks(window[end:end + MAX_LINE])
    middle = normalize_breaks(window[start:end])
    before = "\n".join(before.rsplit("\n", 3)[-3:])
    after = "\n".join(after.split("\n", 3)[:3])
    # Share a single display budget. Keep all of the hit even if a case fold expands it.
    room = max(0, MAX_LINE - len(middle))
    left = min(len(before), max(room // 2, room - len(after)))
    prefix = before[-left:] if left else ""
    snippet = prefix + middle + after[:room - left]
    return Preview(TEXT, text=snippet.replace("\0", "\N{REPLACEMENT CHARACTER}"), more=True,
                   start_line=line - prefix.count("\n"))


def decode(data: bytes, *, whole: bool, encoding: str = "utf-8") -> str | None:
    """Decode a bounded preview strictly. Unmarked text defaults to UTF-8, a signature always wins."""
    codec = initial_encoding(data, content_encoding(encoding))
    if codec is None:
        return None
    try:
        # A final character cut by the limit is no reason to call a file binary.
        text = codecs.getincrementaldecoder("utf-8" if codec == "auto" else codec)().decode(data, final=whole)
    except UnicodeDecodeError:
        return None
    if codec.startswith("utf-16") and binary_text(text):
        return None
    return text.replace("\0", "\N{REPLACEMENT CHARACTER}")


def _cut(text: str) -> tuple[str, bool]:
    lines = text.splitlines()
    long = any(len(line) > MAX_LINE for line in lines[:MAX_LINES])
    return "\n".join(line[:MAX_LINE] for line in lines[:MAX_LINES]), long or len(lines) > MAX_LINES


def _archive(node: Node, reader: ArchiveReader, cancel: threading.Event | None) -> Preview:
    """The first members by path, from the archive's directory only: nothing is extracted."""
    inventory = read_archive(node, reader=reader, cancel=cancel)
    lines: list[tuple[str, int]] = []
    more = bool(inventory.rejected)
    stack = [(child, "") for child in reversed(inventory.children)]
    while stack:
        entry, above = stack.pop()
        if len(lines) >= MAX_MEMBERS:
            more = True
            break
        path = f"{above}{entry.name}{'/' if entry.is_dir else ''}"
        lines.append((path, entry.size))
        stack.extend((child, path) for child in reversed(entry.children))
    return Preview(ARCHIVE, lines=tuple(lines), more=more)
