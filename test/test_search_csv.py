"""Full search CSVs share the GUI's traversal order and the CLI's cancellation protocol."""

from __future__ import annotations

import csv
import json
import threading
from array import array
from pathlib import Path

import pytest

from je_file_tree import cli, cli_reports
from je_file_tree.core import search_export
from je_file_tree.core.content_search import ContentMatches
from je_file_tree.core.node import Node
from je_file_tree.core.search import file_result

_COLUMNS = ["path", "kind", "size_bytes", "counted_bytes", "modified_unix", "error"]


def _report(target):
    assert target.read_bytes().startswith(b"\xef\xbb\xbf")
    with target.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


@pytest.fixture
def logs(tmp_path):
    root = tmp_path / "private"
    root.mkdir()
    for i in (1, 17, 32_777):
        (root / f"編譯, {i}.log").write_bytes(b"a\r\n" * (i - 1) + "警告\r\n警告".encode("cp950"))
    (root / "skip.log").write_bytes(b"ok")
    (root / "other.cpp").write_bytes("警告".encode("cp950"))
    return root


@pytest.mark.parametrize("summary", [False, True])
@pytest.mark.parametrize("numbered", [False, True])
def test_search_csv_lists_all_beyond_limit_and_keeps_ci_stdout_private(
        logs, tmp_path, capsys, summary, numbered, monkeypatch):
    target = tmp_path / "results.csv"
    args = ["search", str(logs), "--name", "*.log", "--contains", "警告", "--encoding", "cp950", "--limit", "1",
            "--csv", str(target)]
    if numbered:
        args.append("-n")
    if summary:
        args.append("--ci-summary")
        monkeypatch.setattr(cli_reports, "_entry", lambda _node: pytest.fail("unnecessary JSON details"))
        monkeypatch.setattr(cli_reports.heapq, "nlargest", lambda *a, **k: pytest.fail("unnecessary ranking"))
    assert cli.main(args) == cli.OK
    streams = capsys.readouterr()
    assert not streams.err
    reports = list(map(json.loads, streams.out.splitlines()))
    document = reports[-1]
    assert document["count"] == 3 and document["complete"]
    assert document["contents"]["read"] == 4
    if summary:
        assert len(reports) == 1 and "private" not in streams.out
        assert not {"listed", "path", "matches", "line", "first_match_line"} & document.keys()
    else:
        assert len(reports) == 2 and document["listed"] == 1
        (largest,) = document["matches"]
        assert largest.get("line") == (32_777 if numbered else None)
    columns, rows = _report(target)
    assert columns == _COLUMNS + (["first_match_line"] if numbered else [])
    assert len(rows) == document["count"]
    assert sum(int(r["counted_bytes"]) for r in rows) == document["bytes"]
    assert {Path(r["path"]).name: r.get("first_match_line") for r in rows} == {
        f"編譯, {i}.log": str(i) if numbered else None for i in (1, 17, 32_777)}
    assert "警告" not in target.read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("summary", [False, True])
def test_search_csv_keeps_nested_accounting_and_expands_name(logs, tmp_path, capsys, summary):
    target = tmp_path / "tree-%d-%%.csv"
    args = ["search", str(tmp_path), "--name", "*", "--limit", "1", "--csv", str(target)]
    if summary:
        args.append("--ci-summary")
    assert cli.main(args) == cli.OK
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    (actual,) = tmp_path.glob("tree-????????-%.csv")
    columns, rows = _report(actual)
    assert columns == _COLUMNS and len(rows) == report["count"] == 6
    assert rows[0]["path"] == str(logs)
    assert int(rows[0]["counted_bytes"]) == report["bytes"] > 0
    assert all(row["counted_bytes"] == "0" for row in rows[1:])


def test_empty_search_writes_only_headers_and_no_query(logs, capsys, tmp_path):
    target = tmp_path / "empty.csv"
    assert cli.main(["search", str(logs), "--contains", "missing", "--line-number", "--csv", str(target)]) == 0
    assert _report(target) == ([*_COLUMNS, "first_match_line"], [])
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["count"] == 0


@pytest.mark.parametrize("content", [False, True])
def test_search_csv_cancellation_during_write_preserves_existing_file_and_ci_summary(
        logs, tmp_path, capsys, content, monkeypatch):
    target = tmp_path / "kept.csv"
    target.write_bytes(b"prior")
    original = search_export._rows

    def stop_during_export(result, cancel):
        for row in original(result, cancel):
            yield row
            cancel.set()

    monkeypatch.setattr(search_export, "_rows", stop_during_export)
    args = ["search", str(logs), "--name", "*.log", "--csv", str(target), "--ci-summary"]
    if content:
        args.extend(["--contains", "警告", "--encoding", "cp950", "-n"])
    assert cli.main(args) == cli.INTERRUPTED
    streams = capsys.readouterr()
    summary = json.loads(streams.out)
    assert not streams.err and "private" not in streams.out
    assert summary["interrupted"] and summary["count"] is summary["bytes"] is None
    assert not summary["complete"] and (not content or summary["contents"] is None)
    assert target.read_bytes() == b"prior" and not list(tmp_path.glob(".file-tree-*"))


def test_invalid_and_failed_output_is_redacted_and_never_mistaken_for_cancellation(
        logs, capsys, tmp_path, monkeypatch):
    args = ["search", str(logs), "--name", "*.log", "--ci-summary", "--csv"]
    for invalid in ("", str(logs)):
        assert cli.main([*args, invalid]) == cli.INVALID_ARGUMENTS
        streams = capsys.readouterr()
        assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "invalid_arguments"}

    def disk_error(*_args, **_kwargs):
        raise InterruptedError("private disk error")

    monkeypatch.setattr(cli_reports, "export_matches", disk_error)
    assert cli.main([*args, str(tmp_path / "private.csv")]) == cli.IO_ERROR
    streams = capsys.readouterr()
    assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "scan_failed"}


def test_reordered_subset_maps_by_identity_and_refuses_changed_or_invalid_lines(tmp_path):
    cancel = threading.Event()
    a, b, c = files = [Node(name, False, size=i) for i, name in enumerate(("=formula", "b", "c"), 1)]
    found = ContentMatches(files=files, first_lines=array("Q", [17, 2, 500]))
    result = file_result(files, 1, cancel, within=[c, Node("b", False), a])
    target = tmp_path / "refreshed.csv"
    assert search_export.export_matches(result, target, cancel, first_hits=found) == 2
    _, rows = _report(target)
    assert [(r["path"], r["first_match_line"]) for r in rows] == [("c", "500"), ("'=formula", "17")]
    prior = target.read_bytes()
    for wrong in (ContentMatches(files=[Node(a.name, False), b, c], first_lines=found.first_lines),
                  ContentMatches(files=files, first_lines=array("Q", [1, 3])),
                  ContentMatches(files=files, first_lines=array("Q", [0, 2, 3]))):
        with pytest.raises(ValueError):
            search_export.export_matches(result, target, cancel, first_hits=wrong)
        assert target.read_bytes() == prior and not list(tmp_path.glob(".file-tree-*"))


def test_refresh_only_removing_files_streams_line_numbers_without_an_index(tmp_path, monkeypatch):
    cancel = threading.Event()
    nodes = [Node(f"{n}.log", False, size=n) for n in range(527)]
    found = ContentMatches(files=nodes, first_lines=array("Q", range(50, 577)))
    survivors = nodes[3::7]
    result = file_result(nodes, 1, cancel, within=survivors)
    target = tmp_path / "numbers.csv"
    monkeypatch.setattr(ContentMatches, "lines_for", lambda *_: pytest.fail("ordered rows need no lookup"))
    assert search_export.export_matches(result, target, cancel, first_hits=found) == len(survivors)
    _, rows = _report(target)
    assert [(r["path"], int(r["first_match_line"])) for r in rows] == [
        (node.name, 50 + node.size) for node in survivors]


def test_cancel_while_skipping_removed_matches_is_checked_before_the_next_row():
    cancel = threading.Event()
    nodes = [Node(str(n), False) for n in range(51)]
    found = ContentMatches(files=nodes, first_lines=array("Q", range(1, 52)))
    lines = search_export._refreshed_lines([nodes[0], nodes[-1]], found, cancel)
    assert next(lines) == 1
    cancel.set()
    with pytest.raises(InterruptedError):
        next(lines)


def test_line_mapping_after_a_partial_reorder_does_not_replay_the_sorted_prefix():
    cancel = threading.Event()
    nodes = [Node(str(n), False) for n in range(20)]
    found = ContentMatches(files=nodes, first_lines=array("Q", range(1, 21)))
    revised = [nodes[i] for i in (1, 3, 5, 7, 4, 12, 6, 9)]
    assert list(search_export._refreshed_lines(revised, found, cancel)) == [2, 4, 6, 8, 5, 13, 7, 10]
