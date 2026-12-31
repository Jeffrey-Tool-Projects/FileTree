"""First matching line numbers have the same limits, ordering and text boundaries as content search."""

from __future__ import annotations

import codecs
import io
import json
import threading
from pathlib import Path

import pytest

from je_file_tree import cli
from je_file_tree.core import content_search as content
from je_file_tree.core.scanner import scan


def _line(data, word, encoding="auto", limit=None):
    stream = io.BytesIO(data)
    wanted = content._Wanted(word, encoding, locate=True)
    size = len(data)
    limit = size if limit is None else limit
    line = content._look_in(stream, wanted, limit, threading.Event(), size=size)
    assert stream.tell() <= limit
    return line


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16le", "utf-16be", "utf-16"])
@pytest.mark.parametrize(("suffix", "word"), [
    ("AßE", "sse"), ("Oﬃce", "OFFICE"), ("警告\n部署暫停", "警告\n部署"),
    ("🙂warn", "🙂W"), ("first\nsecond", "\nsecond"), ("WARNING", "w"),
])
def test_split_characters_and_matches_start_on_the_same_line(monkeypatch, encoding, suffix, word):
    monkeypatch.setattr(content, "_HEAD", 4)
    prefix = "x\r\n\r\n🙂\rA\vB\fC\x1cD\x1dE\x1eF\x85G\u2028H\u2029"
    data = (prefix + suffix).encode(encoding)
    for step in (1, 2, 3, 7, 11, 30, 63):
        monkeypatch.setattr(content, "_CHUNK", step)
        selected = encoding if encoding in ("utf-16le", "utf-16be") else "auto"
        # The query starts at or within the final line, before its terminating newline.
        assert _line(data, word, selected) == len(prefix.splitlines()) + 1


@pytest.mark.parametrize("step", [1, 2, 3, 8, 21, 77])
def test_crlf_at_either_end_of_an_overlap_and_a_leading_lf(monkeypatch, step):
    monkeypatch.setattr(content, "_HEAD", step)
    monkeypatch.setattr(content, "_CHUNK", step)
    for padding in range(20):
        prefix = b"." * padding + b"\r\r\nx\r\n"
        data = prefix + b"abc\r\nFAIL\nstill failing\n"
        for query in ["abc", "abc\r\nfail", "bc\r\nFAIL\nstill", "\r\nfail", "\nFAIL"]:
            assert _line(data, query) == 4
        for query in ["F", "Fail", "fail\nstill", "FAIL\nstill failing\n"]:
            assert _line(data, query) == 5


def test_legacy_files_signatures_and_byte_limit(monkeypatch):
    monkeypatch.setattr(content, "_HEAD", 5)
    monkeypatch.setattr(content, "_CHUNK", 1)
    notice = "第一行\r\n測試\n建置警告"
    data = notice.encode("cp950")
    assert _line(data, "警告", "cp950") == 3
    assert _line(data, "警告", "cp950", len(data) - 1) == content.SHORTENED
    assert _line(codecs.BOM_UTF16_BE + notice.encode("utf-16be"), "警告", "cp950") == 3


def test_long_logs_are_read_once_and_only_requested_hits_are_indexed(tmp_path, monkeypatch):
    for i in range(100):
        prefix = b"ok\r\n" * (i + (20_000 if i == 43 else 0))
        (tmp_path / f"{i}.log").write_bytes(prefix + (b"Error\nerror" if i % 2 else b"ok"))
    files = scan(tmp_path).root.children
    real, opened = content.opened, []

    def track(node):
        opened.append(node)
        return real(node)

    monkeypatch.setattr(content, "opened", track)
    result = content.search_contents(iter(files), "Error", capture="lines")
    assert len(opened) == len(files) and set(opened) == set(files)
    expected = [f for f in files if int(f.name[:-4]) % 2]
    assert result.files == expected
    assert result.count == len(result.first_lines) == 50
    cancel = threading.Event()
    wanted = expected[::3] + [next(f for f in expected if f.name == "43.log")]
    assert result.lines_for(wanted, cancel) == {
        f: int(f.name[:-4]) + (20_001 if f.name == "43.log" else 1) for f in wanted
    }
    assert not result.lines_for(scan(tmp_path).root.children, cancel)
    cancel.set()
    assert not result.lines_for(expected, cancel)
    assert len(opened) == len(files)


def test_line_numbers_do_not_change_default_capture_or_failure_counts(tmp_path):
    (tmp_path / "found").write_bytes(b"\nOk\nOk")
    (tmp_path / "broken").write_bytes(b"Ok\xc2")
    (tmp_path / "absent").write_bytes(b"fine")
    (tmp_path / "not_text").write_bytes(b"\0\0Ok")
    files = scan(tmp_path).root.children
    for mode in (True, False, "lines"):
        found = content.search_contents(files, "ok", capture=mode, encoding="utf-8")
        assert (found.read, found.count, found.binary, found.unreadable) == (2, 1, 1, 1)
        assert len(found.files) == int(bool(mode))
        assert list(found.first_lines) == ([2] if mode == "lines" else [])


def _report(capsys, root, *options):
    assert cli.main(["search", str(root), "--contains", "警告", "--encoding", "cp950", *options]) == cli.OK
    raw = capsys.readouterr().out
    assert "警告" not in raw and "confidential" not in raw
    return json.loads(raw.splitlines()[-1])


def test_line_numbers_are_opt_in_and_never_in_ci_totals(tmp_path, capsys):
    for name, lines in [("small.txt", 0), ("large.txt", 21000), ("middle.txt", 18)]:
        text = "ok\r\n" * lines + "confidential 警告\r\n警告"
        (tmp_path / name).write_bytes(text.encode("cp950"))
    ordinary = _report(capsys, tmp_path)
    assert ordinary["count"] == 3 and all("line" not in row for row in ordinary["matches"])
    for flag in ("--line-number", "-n"):
        limited = _report(capsys, tmp_path, flag, "--limit", "2")
        assert limited["count"] == 3 and limited["listed"] == 2
        assert [(Path(r["path"]).name, r["line"]) for r in limited["matches"]] == [
            ("large.txt", 21001), ("middle.txt", 19)]
        summary = _report(capsys, tmp_path, flag, "--ci-summary")
        assert "matches" not in summary and "line" not in summary
        assert summary == _report(capsys, tmp_path, "--ci-summary")


def test_requesting_line_numbers_without_a_word_stops_before_scan(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "scan", lambda *_a, **_kw: pytest.fail("should not scan"))
    code = cli.main(["search", str(tmp_path), "--name", "*.log", "--line-number"])
    assert code == cli.INVALID_ARGUMENTS
    assert "--line-number requires --contains" in capsys.readouterr().err
