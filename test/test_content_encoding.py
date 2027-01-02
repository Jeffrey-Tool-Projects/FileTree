"""An explicit encoding applies to unmarked text, with the same match and reporting rules as auto."""

from __future__ import annotations

import codecs
import json
import locale

import pytest

from je_file_tree import cli
from je_file_tree.core import content_search as content
from je_file_tree.core.scanner import scan

SAMPLES = {
    "utf-8": "部署 β Straße", "utf-16le": "部署 β Straße", "utf-16be": "部署 β Straße",
    "big5": "登入警告", "cp950": "價格 €", "gb18030": "部署失败", "shift-jis": "テスト失敗",
    "cp932": "リリース失敗", "cp949": "빌드 실패", "cp1252": "größe résumé",
}


def _files(root, data):
    for name, block in data.items():
        (root / name).write_bytes(block)
    return scan(root).root.children


@pytest.mark.parametrize("kind", SAMPLES)
@pytest.mark.parametrize("chunk", [1, 7, 65536])
def test_unmarked_readers_work_at_every_byte_boundary(tmp_path, monkeypatch, kind, chunk):
    monkeypatch.setattr(content, "_HEAD", 7)
    monkeypatch.setattr(content, "_CHUNK", chunk)
    text = SAMPLES[kind]
    data = ("prefix " + text).encode(kind)
    files = _files(tmp_path, {"build.log": data})
    assert set(content.ENCODINGS) == {"auto", *SAMPLES}
    found = content.search_contents(files, "X " + text.upper(), encoding=kind)
    assert found.files == files and found.read == 1
    assert not found.binary and not found.unreadable
    short = content.search_contents(files, text, encoding=kind, byte_limit=len(data) - 1)
    assert not short.files and short.shortened == 1 and not short.unreadable


@pytest.mark.parametrize(("label", "key"), [
    ("UTF8", "utf-8"), ("utf_8_sig", "utf-8"), ("UTF-16-BE", "utf-16be"), ("utf_16_le", "utf-16le"),
    ("BIG5", "big5"), ("GB18030", "gb18030"), ("SJIS", "shift-jis"), ("SHIFT_JIS", "shift-jis"),
    ("Windows-1252", "cp1252"), ("CP-950", "cp950"), (" cp949 ", "cp949"), ("CP932", "cp932"),
])
def test_full_and_summary_cli_match_the_selected_encoding_and_keep_the_query_private(
        tmp_path, capsys, label, key):
    query = SAMPLES[key]
    _files(tmp_path, {"build.log": query.encode(key), "skipped.txt": b"\0something"})
    args = ["search", str(tmp_path), "--name", "*.log", "--contains", query.upper(), "--encoding", label]
    assert cli.main(args) == cli.OK
    _, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert cli.main([*args, "--ci-summary"]) == cli.OK
    streams = capsys.readouterr()
    private = json.loads(streams.out)
    assert not streams.err and len(streams.out.splitlines()) == 1
    assert "build.log" not in streams.out and query not in json.dumps(private, ensure_ascii=False)
    assert private["complete"] and private["count"] == report["count"] == 1
    assert private["contents"] == report["contents"] and private["contents"]["read"] == 1


@pytest.mark.parametrize("key", content.ENCODINGS)
def test_marked_utf16_and_utf8_win_over_the_unmarked_preference(tmp_path, key):
    message = "記錄 Å Straße"
    entries = _files(tmp_path, {
        "a": message.encode("utf-8-sig"),
        "b": codecs.BOM_UTF16_LE + message.encode("utf-16le"),
        "c": codecs.BOM_UTF16_BE + message.encode("utf-16be"),
    })
    found = content.search_contents(entries, "記錄 å STRASSE", encoding=key)
    assert found.files == entries and found.count == found.read == 3 and not found.unreadable


def test_explicit_big5_resolves_a_valid_utf8_byte_sequence_even_on_other_systems(tmp_path, monkeypatch):
    monkeypatch.setattr(locale, "getencoding", lambda: "utf-8")
    files = _files(tmp_path, {"report": "警".encode("big5")})
    assert not content.search_contents(files, "警").files
    assert content.search_contents(files, "警", encoding="big5").files == files


@pytest.mark.parametrize(("invalid", "key"), [
    (b"missing\xc3", "utf-8"), (b"missing\xff", "utf-8"), (b"abc", "utf-16le"),
    (b"abc", "utf-16be"), (b"no\x81", "cp932"), (b"\xb5", "cp950"),
])
def test_invalid_bytes_and_incomplete_units_are_not_clean_misses(tmp_path, capsys, invalid, key):
    _files(tmp_path, {"1.log": invalid, "2.log": "needle".encode(key)})
    args = ["search", str(tmp_path), "--contains", "needle", "--encoding", key]
    for extra in [[], ["--ci-summary"]]:
        assert cli.main([*args, *extra]) == cli.INCOMPLETE
        report = json.loads(capsys.readouterr().out.splitlines()[-1])
        assert report["count"] == report["contents"]["unreadable"] == 1
        assert report["contents"]["read"] == 1 and not report["complete"]


@pytest.mark.parametrize("key", content.ENCODINGS)
def test_decoding_options_do_not_turn_zero_filled_binaries_into_searchable_text(tmp_path, key):
    files = _files(tmp_path, {"image": b"\x00" * 80 + "abc".encode("utf-8" if key == "auto" else key)})
    found = content.search_contents(files, "abc", encoding=key)
    assert found.binary == 1 and not found.files


@pytest.mark.parametrize(("key", "tail"), [
    ("utf-8", b"\xc3"), ("big5", b"\xb5"), ("cp950", b"\xb5"), ("cp932", b"\x81"),
    ("utf-16le", b"\x20"), ("utf-16be", b"\x00"),
])
def test_an_incomplete_character_at_eof_matters_even_when_the_last_block_matches(tmp_path, key, tail):
    token = "needle".encode(key)
    files = _files(tmp_path, {"test.log": token + tail})
    for limit in (len(token) + len(tail), 65_536):
        result = content.search_contents(files, "needle", encoding=key, byte_limit=limit)
        assert result.unreadable == 1 and result.read == result.count == 0
    short = content.search_contents(files, "needle", encoding=key, byte_limit=len(token))
    assert short.count == 1 and not short.unreadable


def test_invalid_encoding_does_not_start_the_reader_or_load_arbitrary_codecs(monkeypatch):
    def unexpected(*_args, **_kwargs):
        pytest.fail("invalid selection reached reader")

    monkeypatch.setattr(content, "_look", unexpected)
    for value in ["rot_13", "base64", "utf-7", "zlib", "", "utf16", None, object()]:
        with pytest.raises(ValueError, match="encoding"):
            content.search_contents([None], "abc", encoding=value)


@pytest.mark.parametrize("options", [
    ["--name", "*.txt", "--encoding", "cp950"], ["--name", "*", "--contains", ""],
    ["--contains", "x", "--encoding", "UTF-7"], ["--contains", "x", "--encoding", "private-input"],
])
def test_invalid_cli_combinations_are_rejected_before_the_scan(tmp_path, monkeypatch, capsys, options):
    monkeypatch.setattr(cli, "scan", lambda *_a, **_k: pytest.fail("unusable request reached the scanner"))
    assert cli.main(["search", str(tmp_path), *options, "--ci-summary"]) == cli.INVALID_ARGUMENTS
    streams = capsys.readouterr()
    assert "private-input" not in streams.out + streams.err and str(tmp_path) not in streams.out + streams.err
