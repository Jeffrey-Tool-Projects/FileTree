"""An explicit log excerpt can reach a distant hit without raising ordinary preview limits."""

from __future__ import annotations

import io
import threading
from contextlib import contextmanager

import pytest

from je_file_tree.core import content_search as content
from je_file_tree.core.node import Node
from je_file_tree.core.preview import MAX_LINE, TEXT, PreviewError, read_match_preview
from je_file_tree.core.scanner import scan


def _excerpt(tmp_path, data, query, line, encoding="auto"):
    path = tmp_path / "build.log"
    path.write_bytes(data)
    (node,) = scan(tmp_path).root.children
    return read_match_preview(node, query, line, threading.Event(), encoding=encoding)


@pytest.mark.parametrize(("codec", "encoding", "word"), [
    ("utf-8", "auto", "警告"),
    ("cp950", "cp950", "警告"),
    ("big5", "big5", "警告"),
    ("gb18030", "gb18030", "警告"),
    ("shift_jis", "shift-jis", "警告"),
    ("cp932", "cp932", "警告"),
    ("cp949", "cp949", "경고"),
    ("cp1252", "cp1252", "Straße"),
    ("utf-16le", "utf-16le", "警告"),
    ("utf-16be", "utf-16be", "警告"),
    ("utf-8-sig", "cp950", "🚧警告"),
    ("utf-16", "cp932", "🚧警告"),
])
def test_excerpt_beyond_first_blocks_preserves_text_and_number(tmp_path, codec, encoding, word):
    before = "ok\r\n" * 30_000 + "begin\r\ncompiling\r\n"
    text = before + f"one {word} two\r\ntry again\r\nstop\r\nunrelated"
    excerpt = _excerpt(tmp_path, text.encode(codec), word.upper(), 30_003, encoding)
    assert excerpt.kind == TEXT and excerpt.more and excerpt.start_line == 30_001
    assert excerpt.text == f"begin\ncompiling\none {word} two\ntry again\nstop"


@pytest.mark.parametrize(("term", "source"), [
    ("STRASSE", "Straße"), ("ffi", "ﬃ"), ("fi", "ﬃ"), ("💡K", "💡K"), ("警告", "警告"),
])
def test_very_long_line_keeps_original_letters_at_a_block_seam(tmp_path, term, source):
    before = "ok\n" + "ß" * 4 + "a" * (content._HEAD - 12)
    text = before + source + "z" * 100_000
    assert len(before.encode()) == content._HEAD - 1
    excerpt = _excerpt(tmp_path, text.encode(), term, 2)
    assert excerpt.start_line == 2 and len(excerpt.text) == MAX_LINE
    assert source in excerpt.text and excerpt.text.startswith("a") and excerpt.text.endswith("z")


@pytest.mark.parametrize("query", ["error\nmessage", "\nmessage", "error\r", "\r\nmessage"])
def test_query_spanning_lines_is_replayed_with_exact_line_endings(tmp_path, query):
    before = "ok\n" * 500 + "a\rb\u2028c\u2029"
    text = before + "ERROR\r\nmessage\nlast"
    query = query.replace("error\n", "error\r\n")
    excerpt = _excerpt(tmp_path, text.encode(), query, 504, "utf-8")
    assert excerpt.text == "b\nc\nERROR\nmessage\nlast"
    assert excerpt.start_line == 502


def test_rejects_changed_files_wrong_line_and_absent_text(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"one\nsecond")
    (node,) = scan(tmp_path).root.children
    cancel = threading.Event()
    with pytest.raises(PreviewError):
        read_match_preview(node, "second", 3, cancel, encoding="auto")
    for query in ("", "x" * (MAX_LINE + 1), "missing"):
        with pytest.raises((OSError, ValueError)):
            read_match_preview(node, query, 1, cancel, encoding="auto")
    path.write_bytes(b"one\nsecond, updated")
    with pytest.raises(OSError):
        read_match_preview(node, "second", 2, cancel, encoding="auto")


def test_stops_between_blocks_and_never_probes_beyond_the_search_limit(monkeypatch):
    stop = threading.Event()
    limit = 3 * content._HEAD
    monkeypatch.setattr(content, "BYTE_LIMIT", limit)
    data = b"z" * limit + b"secret"
    node = Node("build.log", False, size=len(data))
    reads = []
    early = False

    class Stream(io.BytesIO):
        def read(self, n=-1):
            block = super().read(n)
            reads.append(self.tell())
            if early:
                stop.set()
            return block

    @contextmanager
    def opened(_node):
        yield Stream(data)

    monkeypatch.setattr(content, "opened", opened)
    with pytest.raises(ValueError):
        read_match_preview(node, "secret", 1, stop, encoding="auto")
    assert max(reads) == limit
    reads.clear()
    early = True
    with pytest.raises(InterruptedError):
        read_match_preview(node, "secret", 1, stop, encoding="auto")
    assert reads == [content._HEAD]
    with pytest.raises(InterruptedError):
        read_match_preview(node, "secret", 1, stop, encoding="auto")
    assert reads == [content._HEAD]


@pytest.mark.parametrize(("encoding", "word", "bad"), [
    ("utf-8", "警告", b"\xff"),
    ("cp950", "警告", b"\x81\x00"),
    ("cp932", "警告", b"\x81\x00"),
    ("cp949", "경고", b"\x81\x00"),
    ("gb18030", "警告", b"\xff\x00"),
    ("utf-16le", "警告", b"\0\xdc"),
])
def test_optional_suffix_stops_at_bad_data_but_preserves_a_split_character(
        tmp_path, monkeypatch, encoding, word, bad):
    first = ("ready\r\n" * 20 + "WARN: ").encode(encoding)
    tail = word.encode(encoding)
    for split in range(1, len(tail)):
        monkeypatch.setattr(content, "_HEAD", len(first) + split)
        data = first + tail + bad + "unrelated".encode(encoding)
        excerpt = _excerpt(tmp_path, data, "warn", 21, encoding)
        assert excerpt.start_line == 19
        assert excerpt.text == f"ready\nready\nWARN: {word}"


def test_invalid_character_in_the_matching_block_is_still_rejected(tmp_path):
    for tail in (b"\xff", b"\xe8"):
        with pytest.raises(UnicodeDecodeError):
            _excerpt(tmp_path, b"found" + tail, "found", 1, "utf-8")


def test_following_text_does_not_extend_the_read_past_the_search_limit(monkeypatch, tmp_path):
    data = b"x" * (content._HEAD - 4) + b"WARN" + b"ok" + b"beyond"
    monkeypatch.setattr(content, "BYTE_LIMIT", content._HEAD + 2)
    excerpt = _excerpt(tmp_path, data, "warn", 1, "utf-8")
    assert excerpt.text.endswith("WARNok")
