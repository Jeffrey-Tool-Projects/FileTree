"""Find which of the files a search already found contain a text.

Only recorded regular files are read, through the same guard as previews: a file that changed since the scan or
became a link is refused, and nothing is written. Files kept only online are recognised from the scan and never
opened, so no search downloads them. Files that are not text are left after their first block, and at most
``BYTE_LIMIT`` of each file is read. Every file left out is counted by its reason.

Upper and lower case are the same. UTF-8, and UTF-16 with a byte-order mark, are read as such; other text is read
in the system's own encoding (Big5 on a Traditional Chinese Windows).
"""

from __future__ import annotations

import codecs
import locale
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import BinaryIO

from je_file_tree.core.archives import opened
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.preview import marked_encoding
from je_file_tree.core.snapshot import unpack_snapshot

BYTE_LIMIT = 16 << 20
_HEAD = 64 << 10
_CHUNK = 1 << 20
# Opening and checking a file costs more than looking through it. Measured on 64,127 files of 59 GB on NTFS, NVMe
# (2026-12-23): 1.00 ms a file with one thread, 0.57 with two, 0.43 with four, 0.42 with eight, 0.44 with sixteen.
_WORKERS = 4
_BATCH = 32
FOUND, ABSENT, SHORTENED, BINARY, ONLINE, UNREADABLE = (
    "found", "absent", "shortened", "binary", "online", "unreadable")


@dataclass(slots=True)
class ContentMatches:
    """The files that contain the text, how many were read, and how many were not and why."""

    files: list[Node] = field(default_factory=list)
    read: int = 0
    online: int = 0  # kept only online: reading them would download them
    binary: int = 0
    unreadable: int = 0  # no access, gone, or changed since the scan
    shortened: int = 0  # read, not found, but only looked at up to the limit


class _Wanted:
    """The text in the forms the two ways of looking need."""

    def __init__(self, text: str) -> None:
        self.folded = text.casefold()
        # No character of UTF-8 can be mistaken for part of another, so when only ASCII letters have two cases
        # the bytes can be compared without decoding the file.
        plain = all(char.isascii() or char.lower() == char.upper() for char in text)
        self.raw = text.lower().encode("utf-8", "surrogatepass") if plain else None


def search_contents(files: Sequence[Node], text: str, *, byte_limit: int = BYTE_LIMIT,
                    cancel: threading.Event | None = None,
                    progress: Callable[[int], None] | None = None) -> ContentMatches | None:
    """The ``files`` that contain ``text``; None when cancelled. ``progress`` gets how many are done."""
    if not text:
        raise ValueError("expected a text to look for")
    cancel = cancel if cancel is not None else threading.Event()
    wanted, matches, done = _Wanted(text), ContentMatches(), 0

    def look(batch: Sequence[Node]) -> list[tuple[Node, str]]:
        outcomes = []
        for node in batch:
            if cancel.is_set():
                break
            give_way()
            outcomes.append((node, _look(node, wanted, byte_limit, cancel)))
        return outcomes

    batches = [files[start:start + _BATCH] for start in range(0, len(files), _BATCH)]
    with ThreadPoolExecutor(_WORKERS, thread_name_prefix="file-tree-contents") as pool:
        for outcomes in pool.map(look, batches):
            if cancel.is_set():
                return None  # the batches still waiting end at once
            for node, outcome in outcomes:
                _count(matches, node, outcome)
            done += len(outcomes)
            if progress is not None:
                progress(done)
    return matches


def _count(matches: ContentMatches, node: Node, outcome: str) -> None:
    if outcome in (BINARY, ONLINE, UNREADABLE):
        setattr(matches, outcome, getattr(matches, outcome) + 1)
    else:
        matches.read += 1
        matches.shortened += outcome == SHORTENED
        if outcome == FOUND:
            matches.files.append(node)


def _look(node: Node, wanted: _Wanted, byte_limit: int, cancel: threading.Event) -> str:
    if node.snapshot is not None and not unpack_snapshot(node.snapshot).stored_here:
        return ONLINE
    try:
        with opened(node) as stream:
            return _look_in(stream, wanted, byte_limit, cancel)
    except OSError:  # no access, gone, a link now, or changed since the scan or while it was read
        return UNREADABLE


def _look_in(stream: BinaryIO, wanted: _Wanted, byte_limit: int, cancel: threading.Event) -> str:
    block = stream.read(min(_HEAD, byte_limit))
    encoding = _encoding(block)
    if encoding is None:
        return BINARY
    if encoding.startswith("utf-8") and wanted.raw is not None:
        text, fold, length = wanted.raw, bytes.lower, len(wanted.raw)
    else:
        decoder = codecs.getincrementaldecoder(encoding)("replace")
        text, length = wanted.folded, len(wanted.folded)

        def fold(data: bytes) -> str:
            return decoder.decode(data).casefold()
    left, kept = byte_limit - len(block), text[:0]
    while block and not cancel.is_set():
        part = kept + fold(block)
        if text in part:
            return FOUND
        kept = part[len(part) - length + 1:] if length > 1 else text[:0]
        block = stream.read(min(_CHUNK, left))
        left -= len(block)
    return SHORTENED if left <= 0 and stream.read(1) else ABSENT


def _encoding(head: bytes) -> str | None:
    """How to read a file that begins with ``head``; None when it does not look like text."""
    encoding = marked_encoding(head)
    if encoding != "utf-8":
        return encoding
    if b"\0" in head:
        return None
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head)  # a character cut at the end is no error
    except UnicodeDecodeError:
        system = codecs.lookup(locale.getencoding()).name
        return system if system != "utf-8" else "latin-1"
    return encoding
