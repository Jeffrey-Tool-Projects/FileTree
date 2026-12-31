"""Find which of the files a search already found contain a text.

Only recorded regular files are read, through the same guard as previews: a file that changed since the scan or
became a link is refused, and nothing is written. Files kept only online are recognised from the scan and never
opened, so no search downloads them. Files that are not text are left after their first block, and at most
``BYTE_LIMIT`` of each file is read. Every file left out is counted by its reason.

UTF-8 and UTF-16 signatures take precedence. Unmarked text uses the selected encoding or the first non-ASCII
sample in automatic mode. The sample is tried as UTF-8, then in the system encoding or Latin-1.
"""

from __future__ import annotations

import codecs
import locale
import threading
from array import array
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from itertools import islice
from typing import BinaryIO, Literal

from je_file_tree.core.archives import opened
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.core.text_encoding import ENCODINGS as ENCODINGS  # noqa: PLC0414 - public list of supported encodings
from je_file_tree.core.text_encoding import binary_text, content_encoding, initial_encoding

BYTE_LIMIT = 16 << 20
_HEAD = 64 << 10
# A 2 MiB multilingual log took 579 KiB of extra memory to fold at 64 KiB vs 8,738 KiB at 1 MiB.
_CHUNK = 64 << 10
_SAMPLE = 4096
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
    unreadable: int = 0  # inaccessible, gone, changed, or undecodable with the selected encoding
    shortened: int = 0  # read, not found, but only looked at up to the limit
    count: int = 0
    size: int = 0
    first_lines: array[int] = field(default_factory=lambda: array("Q"), repr=False)

    def lines_for(self, nodes: Iterable[Node], cancel: threading.Event) -> dict[Node, int]:
        """Map only listed nodes to first hits, without keeping a second index of every file."""
        if not self.first_lines or cancel.is_set():
            return {}
        # Zero cannot be a line number. Reuse a single table for pending and confirmed nodes.
        numbers = dict.fromkeys(nodes, 0)
        missing = len(numbers)
        for index, node in enumerate(self.files):
            if not missing:
                break
            if cancel.is_set():
                return {}
            if numbers.get(node) == 0:
                numbers[node] = self.first_lines[index]
                missing -= 1
        return {node: line for node, line in numbers.items() if line} if missing else numbers


class _Wanted:
    """A prepared caseless query shared across all reader threads."""

    def __init__(self, text: str, encoding: str = "auto", *, locate: bool = False) -> None:
        self.encoding = content_encoding(encoding)
        self.folded = text.casefold()
        self.locate = locate
        # Keep one character of lookahead even for single-letter queries, to count split CRLF once.
        self.overlap = max(int(locate), len(self.folded) - 1)


def _breaks(text: str, end: int) -> int:
    """Count line breaks before end, with the same separators as the preview's splitlines()."""
    if end <= 0:
        return 0
    total = text.count("\n", 0, end)
    if "\r" in text:
        # If a CR is consumed just before an LF, count the pair when we consume that LF.
        total += text.count("\r", 0, end) - text.count("\r\n", 0, end + 1)
    for separator in "\v\f\x1c\x1d\x1e\x85\u2028\u2029":
        if separator in text:
            total += text.count(separator, 0, end)
    return total


class _Matcher:
    """Keep the folded overlap and its line number, never a copy of the matching log line."""

    def __init__(self, wanted: _Wanted) -> None:
        self.wanted = wanted
        self.kept = ""
        self.line = 1

    def feed(self, characters: str) -> str | int | None:
        part = self.kept + characters.casefold()
        at = part.find(self.wanted.folded)
        if at >= 0:
            return self.line + _breaks(part, at) if self.wanted.locate else FOUND
        consumed = max(0, len(part) - self.wanted.overlap)
        if self.wanted.locate:
            self.line += _breaks(part, consumed)
        self.kept = part[consumed:]
        return None


def search_contents(files: Iterable[Node], text: str, *, byte_limit: int = BYTE_LIMIT,
                    cancel: threading.Event | None = None,
                    progress: Callable[[int], None] | None = None, capture: bool | Literal["lines"] = True,
                    encoding: str = "auto") -> ContentMatches | None:
    """Return the matching files and the number checked, or None when cancelled.

    An explicit encoding applies only to unmarked files. Count decoding failures as unreadable.
    With capture disabled, keep only the count and logical size of matches and outcome totals.
    With capture="lines", record the one-based first matching line alongside each file.
    Read ahead in bounded batches while reporting progress and matches in input order.
    """
    if not text:
        raise ValueError("expected a text to look for")
    if type(byte_limit) is not int or byte_limit < 0:
        raise ValueError("expected a nonnegative byte limit")
    cancel = cancel if cancel is not None else threading.Event()
    if cancel.is_set():
        return None
    wanted, matches, done = _Wanted(text, encoding, locate=capture == "lines"), ContentMatches(), 0

    def look(batch: Sequence[Node]) -> list[tuple[Node, str | int]]:
        outcomes = []
        for node in batch:
            if cancel.is_set():
                break
            give_way()
            outcomes.append((node, _look(node, wanted, byte_limit, cancel)))
        return outcomes

    with closing(_batches(files, look, cancel)) as batches:
        for outcomes in batches:
            if cancel.is_set():
                return None
            for node, outcome in outcomes:
                _count(matches, node, outcome, capture=bool(capture))
            done += len(outcomes)
            if progress is not None:
                progress(done)
    return None if cancel.is_set() else matches


def _batches(files: Iterable[Node], look: Callable[[Sequence[Node]], list[tuple[Node, str | int]]],
             cancel: threading.Event) -> Iterator[list[tuple[Node, str | int]]]:
    # Submitting all 120,000 test files before collecting results used 16 MB for queues and rows.
    pending = deque()
    source = iter(files)
    with ThreadPoolExecutor(_WORKERS, thread_name_prefix="file-tree-contents") as pool:
        try:
            while not cancel.is_set():
                batch = list(islice(source, _BATCH))
                if not batch or cancel.is_set():
                    break
                pending.append(pool.submit(look, batch))
                if len(pending) >= _WORKERS * 4:
                    yield pending.popleft().result()
            while pending and not cancel.is_set():
                yield pending.popleft().result()
        finally:
            for future in pending:
                future.cancel()


def _count(matches: ContentMatches, node: Node, outcome: str | int, *, capture: bool) -> None:
    if isinstance(outcome, int):
        matches.first_lines.append(outcome)
        outcome = FOUND
    if outcome in (BINARY, ONLINE, UNREADABLE):
        setattr(matches, outcome, getattr(matches, outcome) + 1)
    else:
        matches.read += 1
        matches.shortened += outcome == SHORTENED
        if outcome == FOUND:
            matches.count += 1
            matches.size += node.size
            if capture:
                matches.files.append(node)


def _look(node: Node, wanted: _Wanted, byte_limit: int, cancel: threading.Event) -> str | int:
    if node.snapshot is not None and not unpack_snapshot(node.snapshot).stored_here:
        return ONLINE
    try:
        with opened(node) as stream:
            return _look_in(stream, wanted, byte_limit, cancel, size=node.size)
    except (OSError, UnicodeDecodeError):  # refused, changed since the scan, or not in the selected encoding
        return UNREADABLE


def _look_in(stream: BinaryIO, wanted: _Wanted, byte_limit: int, cancel: threading.Event,
             *, size: int | None = None) -> str | int:
    if cancel.is_set():
        return ABSENT
    return _read_until(stream, wanted.encoding, byte_limit, cancel, _Matcher(wanted).feed, size=size)


def read_match_window(node: Node, text: str, cancel: threading.Event, *,
                      encoding: str, padding: int) -> tuple[int, str]:
    """Recheck a single hit, retaining only its decoded block and bounded context on either side."""
    if not text or padding < 1:
        raise ValueError("Expected a search term and positive window size")
    wanted = _Wanted(text, encoding, locate=True)
    matcher = _Matcher(wanted)
    keep = padding + len(wanted.folded)
    window = ""

    def capture(characters: str) -> str | int | None:
        nonlocal window
        found = matcher.feed(characters)
        if found is None:
            window = characters[-keep:] if len(characters) >= keep else (window + characters)[-keep:]
        else:
            window += characters
        return found

    def follow(decoder: codecs.IncrementalDecoder | None, left: int) -> None:
        nonlocal window
        if left and not cancel.is_set() and wanted.folded not in window[:-padding].casefold():
            # A search may stop at the last character of a block. Add only the nearby suffix.
            window += _following_text(stream.read(min(left, padding * 4)), decoder)[:padding]

    if cancel.is_set():
        raise InterruptedError("Preview stopped")
    with opened(node) as stream:
        line = _read_until(stream, wanted.encoding, BYTE_LIMIT, cancel, capture, size=node.size, follow=follow)
    if cancel.is_set():
        raise InterruptedError("Preview stopped")
    if not isinstance(line, int):
        raise ValueError("No matching text in this file")
    return line, window


def _following_text(data: bytes, decoder: codecs.IncrementalDecoder | None) -> str:
    """Stop optional context at the first invalid character after an already validated hit."""
    if decoder is None:
        return _first_text(data)[1]
    state = decoder.getstate()
    try:
        return decoder.decode(data)
    except UnicodeDecodeError as error:
        # Incremental decoders prepend unconsumed bytes from the preceding block.
        decoder.setstate(state)
        return decoder.decode(data[:max(0, error.start - len(state[0]))])


def _read_until(stream: BinaryIO, preference: str, byte_limit: int, cancel: threading.Event,
                consume: Callable[[str], str | int | None], *, size: int | None,
                follow: Callable[[codecs.IncrementalDecoder | None, int], None] | None = None) -> str | int:
    """Decode bounded text in file order until the consumer accepts a block."""
    block = stream.read(min(_HEAD, byte_limit))
    encoding = initial_encoding(block, preference)
    if encoding is None:
        return BINARY
    errors = "replace" if preference == "auto" else "strict"
    decoder = codecs.getincrementaldecoder(encoding)(errors) if encoding != "auto" else None
    left = byte_limit - len(block)
    first = True
    while block and not cancel.is_set():
        if decoder is None and not block.isascii():
            block, left = _sample(stream, block, left)
            decoder, characters = _first_text(block)
        else:
            characters = decoder.decode(block) if decoder else block.decode("ascii")
        if first and encoding.startswith("utf-16") and binary_text(characters):
            return BINARY
        first = False
        # Fold decoded characters even for ASCII queries: a single sharp s can match "ss".
        match = consume(characters)
        if match is not None:
            # A real EOF differs from a chunk boundary. A dangling lead byte in a completely read
            # log must also fail when the last block contains a match.
            if decoder and errors == "strict" and size is not None and byte_limit - left >= size:
                decoder.decode(b"", final=True)
            if follow is not None:
                follow(decoder, left)
            return match
        if not left or cancel.is_set():
            break
        block = stream.read(min(_CHUNK, left))
        left -= len(block)
    if not cancel.is_set():
        if not left and (size > byte_limit if size is not None else stream.read(1)):
            return SHORTENED
        if decoder and errors == "strict":
            decoder.decode(b"", final=True)  # A partial character at EOF is a decoding failure.
    return ABSENT


def _sample(stream: BinaryIO, block: bytes, left: int) -> tuple[bytes, int]:
    # The first high bytes can be a valid UTF-8 sequence by chance (e.g. Big5 警 in 警告).
    # Include some of the following text even if those bytes end a block.
    if left and block[:-_SAMPLE].isascii():
        extra = stream.read(min(left, _SAMPLE))
        return block + extra, left - len(extra)
    return block, left


def _first_text(block: bytes) -> tuple[codecs.IncrementalDecoder, str]:
    """Choose an encoding on the first non-ASCII sample of unmarked text, preserving a split character."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        characters = decoder.decode(block)
    except UnicodeDecodeError:
        system = codecs.lookup(locale.getencoding()).name
        decoder = codecs.getincrementaldecoder(system if system != "utf-8" else "latin-1")("replace")
        return decoder, decoder.decode(block)
    decoder.errors = "replace"
    return decoder, characters
