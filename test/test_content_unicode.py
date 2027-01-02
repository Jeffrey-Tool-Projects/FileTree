"""Unicode letter case and local legacy text must not depend on the block boundary."""

from __future__ import annotations

import codecs
import io
import json
import locale
import threading

import pytest

from je_file_tree import cli
from je_file_tree.core import content_search as content


def _outcome(data: bytes, query: str, *, limit: int | None = None) -> str:
    return content._look_in(io.BytesIO(data), content._Wanted(query),
                            len(data) if limit is None else limit, threading.Event())


@pytest.mark.parametrize(("source", "target"), [
    ("Straße", "STRASSE"),
    ("STRASSE", "straße"),
    ("Maẞe", "MASSE"),
    ("KB", "kb"),
    ("ſearch", "SEARCH"),
    ("oﬃce", "OFFICE"),
    ("İ", "i"),
    ("建置記錄 Straße 正常", "記錄 STRASSE 正常"),
    ("straße包含路徑", "STRASSE包含"),
])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_casefold_is_symmetric_across_bytes_and_read_boundaries(source, target, encoding, monkeypatch):
    assert target.casefold() in source.casefold()
    monkeypatch.setattr(content, "_HEAD", 9)
    for chunk in [1, 2, 3, 7, 16]:
        monkeypatch.setattr(content, "_CHUNK", chunk)
        for prefix in ["", "." * 7, "." * 9, "." * 14]:
            data = (prefix + source).encode(encoding)
            assert _outcome(data, target) == content.FOUND
            assert _outcome(data, target + "zzz") == content.ABSENT


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
def test_leading_signature_is_not_part_of_the_searchable_text(encoding):
    assert _outcome("message".encode(encoding), "\ufeff") == content.ABSENT
    assert _outcome("first\ufeffsecond".encode(encoding), "\ufeff") == content.FOUND
    assert _outcome("ß".encode(encoding), "ss") == content.FOUND


@pytest.mark.parametrize("offset", [-2, -1, 0, 1, 4, 65])
@pytest.mark.parametrize("chunk", [1, 4, 64, 1 << 20])
def test_big5_after_an_ascii_prefix_is_decoded_before_matching_bytes(offset, chunk, monkeypatch):
    monkeypatch.setattr(locale, "getencoding", lambda: "cp950")
    monkeypatch.setattr(content, "_HEAD", 40)
    monkeypatch.setattr(content, "_CHUNK", chunk)
    prefix = b"." * (40 + offset)
    word = "許功蓋".encode("cp950")
    assert b"\\" in word
    assert _outcome(prefix + word, "許功蓋") == content.FOUND
    assert _outcome(prefix + word, ".許") == content.FOUND
    assert _outcome(prefix + word, "\\") == content.ABSENT
    assert _outcome(prefix + word, "許功蓋", limit=len(prefix + word) - 1) == content.SHORTENED
    assert _outcome(prefix + word + b"\\", "\\") == content.FOUND


def test_utf8_split_at_end_of_an_ascii_head_wins_over_system_encoding(monkeypatch):
    monkeypatch.setattr(locale, "getencoding", lambda: "cp950")
    monkeypatch.setattr(content, "_HEAD", 9)
    monkeypatch.setattr(content, "_CHUNK", 1)
    for i in range(4):
        data = ("." * (9 - i) + "大小🙂建置").encode()
        assert _outcome(data, ".大小🙂建置") == content.FOUND
        assert _outcome(data, "置", limit=len(data) - 1) == content.SHORTENED
    assert _outcome(codecs.BOM_UTF8 + "許功".encode("cp950"), "許功") == content.ABSENT


def test_cli_finds_late_legacy_text_without_mistaking_a_trailing_byte_for_a_separator(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(locale, "getencoding", lambda: "cp950")
    (tmp_path / "build.log").write_bytes(b"x" * content._HEAD + "許功蓋".encode("cp950"))
    (tmp_path / "build2.log").write_bytes(b"x" * content._HEAD + "build Straße".encode())
    for query, expected in [("許功蓋", 1), ("\\", 0), ("BUILD STRASSE", 1)]:
        assert cli.main(["search", str(tmp_path), "--contains", query, "--ci-summary"]) == cli.OK
        result = json.loads(capsys.readouterr().out)
        assert result["count"] == expected and result["contents"]["read"] == 2
        assert result["complete"] and not result["partial"]


@pytest.mark.parametrize("boundary", [content._HEAD, content._HEAD + content._CHUNK])
@pytest.mark.parametrize("offset", [-3, -2, -1, 0, 1, 2])
def test_big5_word_starting_like_utf8_is_consistent_across_blocks(boundary, offset, monkeypatch):
    monkeypatch.setattr(locale, "getencoding", lambda: "cp950")
    word = "警告".encode("cp950")
    assert word[:2].decode("utf-8") != "警"
    source = b"-" * (boundary + offset) + word + b" after"
    assert _outcome(source, "-警告 AFTER") == content.FOUND
    assert _outcome(source, word[:2].decode("utf-8")) == content.ABSENT


@pytest.mark.parametrize("ending", ["utf-8", "cp950", "utf-16"])
def test_bytes_after_the_sample_match_across_multiple_tiny_reads(ending, monkeypatch):
    monkeypatch.setattr(locale, "getencoding", lambda: "cp950")
    monkeypatch.setattr(content, "_HEAD", 9)
    monkeypatch.setattr(content, "_SAMPLE", 5)
    monkeypatch.setattr(content, "_CHUNK", 2)
    value = ("建置完成 " + "x" * 16 + "價格 許功蓋警告 test").encode(ending)
    assert _outcome(value, "X價格 許功蓋警告 TEST") == content.FOUND
    assert _outcome(value, "\\") == content.ABSENT
    assert _outcome(value, "告 test", limit=len(value) - 1) == content.SHORTENED


@pytest.mark.parametrize("limit", [0, 1, 5, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20])
def test_known_file_size_avoids_reading_any_byte_beyond_the_limit(limit, monkeypatch):
    monkeypatch.setattr(content, "_HEAD", 11)
    raw = b"x" * 10 + "編譯正常".encode()

    class Limited(io.BytesIO):
        def read(self, amount=-1):
            assert 0 <= amount <= limit - self.tell()
            return super().read(amount)

    stream = Limited(raw)
    check = content._look_in(stream, content._Wanted("missing"), limit, threading.Event(), size=len(raw))
    assert check == content.SHORTENED and stream.tell() == limit


def test_stopping_during_the_read_skips_the_next_block_and_the_end_probe(monkeypatch):
    monkeypatch.setattr(content, "_HEAD", 5)
    stop = threading.Event()

    class Stop(io.BytesIO):
        def read(self, amount=-1):
            assert not stop.is_set()
            stop.set()
            return super().read(amount)

    for limit in [5, 15, 4096]:
        stop.clear()
        stream = Stop(b"0123" + "測試內容".encode())
        content._look_in(stream, content._Wanted("not found"), limit, stop)
        assert stream.tell() == 5
        content._look_in(stream, content._Wanted("not found"), limit, stop)
        assert stream.tell() == 5
