"""Private CLI counts for file queries and duplicate content, with explicit partial-read states."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from test_duplicates import LONG, copies as copies  # noqa: PLC0414 - short and multi-block copies
from je_file_tree import cli, cli_reports
from je_file_tree.core import duplicates
from je_file_tree.core.scanner import scan


def _summary(capsys, *argv, code=cli.OK):
    assert cli.main([*map(str, argv), "--ci-summary"]) == code
    streams = capsys.readouterr()
    assert not streams.err and len(streams.out.splitlines()) == 1
    document = json.loads(streams.out)
    assert document["format"] == "file-tree-cli/1" and document["kind"] == argv[0] + "_summary"
    assert all(type(item) in (int, bool) or item is None for name, item in document.items()
               if name not in {"format", "kind", "contents"})
    assert all(type(item) is int for item in (document.get("contents") or {}).values())
    assert not {"matches", "entries", "root", "roots", "listed", "path"} & document.keys()
    assert "private" not in streams.out.casefold()
    return document


def _no_details(*_args, **_kwargs):
    pytest.fail("A CI record must not construct named detail rows")


@pytest.fixture
def logs(tmp_path):
    root = tmp_path / "private"
    (root / "build").mkdir(parents=True)
    (root / "build" / "private-a.log").write_text("private message", encoding="utf-8")
    (root / "build" / "private-b.log").write_text("PRIVATE message", encoding="utf-16")
    (root / "build" / "other").write_bytes(b"abc")
    (root / "build" / "binary").write_bytes(b"\0private message")
    (root / "ignored").mkdir()
    (root / "ignored" / "private.log").write_text("private message", encoding="utf-8")
    return root


@pytest.mark.parametrize("filters", [
    ("--name", "*"), ("--name", "*.log"), ("--name", "private", "--min-depth", "2"),
    ("--name", "^private-a", "--regex"), ("--name", "ext:log", "--min-size", "1"),
    ("--name", "*.log", "--max-depth", "1"), ("--kind", "folders"), ("--owner", "private missing owner"),
    ("--contains", "PRIVATE"), ("--name", "private*.log", "--contains", "private message"),
    ("--contains", "private", "--exclude-names", "ignored"), ("--contains", "not there"),
])
def test_aggregates_equal_full_reports_before_limits(capsys, logs, monkeypatch, filters):
    args = ["search", str(logs), *filters, "--limit", "1"]
    assert cli.main(args) == cli.OK
    _, reference = map(json.loads, capsys.readouterr().out.splitlines())
    monkeypatch.setattr(cli_reports, "_entry", _no_details)
    monkeypatch.setattr(cli, "_summary", _no_details)
    monkeypatch.setattr(cli_reports.heapq, "nlargest", _no_details)
    summary = _summary(capsys, *args)
    assert summary["complete"] and not summary["partial"] and not summary["interrupted"]
    for key in ("count", "bytes", "contents"):
        assert summary.get(key) == reference.get(key)


def test_content_alone_searches_files_and_rejects_folder_only_conditions(logs, capsys):
    data = _summary(capsys, "search", logs, "--contains", "private")
    assert data["count"] == 3 and data["contents"]["not_text"] == 1 and data["contents"]["read"] == 4
    assert _summary(capsys, "search", logs, "--name", "*", "--contains", "private") == data
    assert cli.main(["search", str(logs), "--contains", "x", "--kind", "folders"]) == cli.INVALID_ARGUMENTS
    streams = capsys.readouterr()
    assert not streams.out and "--contains" in streams.err and "--kind folders" in streams.err


def test_duplicate_summary_rechecks_whole_files_counts_hard_links_once_and_skips_proofs(
        copies, monkeypatch, capsys):
    (copies / "alias.bin").hardlink_to(copies / "a.bin")
    (copies / "third-note.txt").write_bytes(b"hello world")
    args = ("duplicates", copies, "--min-size", "1", "--limit", "1")
    monkeypatch.setattr(cli_reports, "find_duplicates", _no_details)
    monkeypatch.setattr(duplicates, "DuplicateGroup", _no_details)
    monkeypatch.setattr(duplicates, "find_duplicate_folders", _no_details)
    rounds = []
    original = duplicates._Reader.round

    def counted(reader, pool, groups, *, whole):
        found = original(reader, pool, groups, whole=whole)
        assert not reader.digests and not reader.proofs
        rounds.append(whole)
        return found

    monkeypatch.setattr(duplicates._Reader, "round", counted)
    summary = _summary(capsys, *args)
    assert rounds == [False, True]
    assert summary["groups"] == 2 and summary["copies"] == 5
    assert summary["extra_bytes"] == len(LONG) + 2 * len(b"hello world")
    assert summary["complete"] and not summary["partial"] and not summary["unreadable_files"]
    empty = _summary(capsys, "duplicates", copies)
    assert empty["groups"] == empty["copies"] == empty["extra_bytes"] == 0


@pytest.mark.parametrize(("command", "filters"), [
    ("duplicates", ["--min-size", "1"]), ("search", ["--contains", "private"]),
])
def test_read_errors_are_separate_from_scan_coverage(command, filters, capsys, logs, monkeypatch):
    real_scan = cli.scan

    def changed(*args, **kwargs):
        capture = real_scan(*args, **kwargs)
        (logs / "ignored" / "private.log").write_text("changed after listing", encoding="utf-8")
        return capture

    monkeypatch.setattr(cli, "scan", changed)
    summary = _summary(capsys, command, logs, *filters, code=cli.INCOMPLETE)
    assert not summary["partial"] and not summary["complete"] and not summary["errors"]
    if command == "duplicates":
        assert summary["unreadable_files"] == 1
    else:
        assert summary["contents"]["unreadable"] == 1 and summary["count"] == 2


@pytest.mark.parametrize(("command", "filters"), [
    ("duplicates", ["--min-size", "1"]), ("search", ["--name", "private"]),
])
def test_combined_partial_scan_preserves_known_matches_without_paths(command, filters, capsys, logs, tmp_path):
    other = tmp_path / "private elsewhere"
    other.mkdir()
    (other / "private.log").write_text("private message", encoding="utf-8")
    data = _summary(capsys, command, logs, "--also", other, "--exclude", "ignored", *filters, code=cli.INCOMPLETE)
    assert data["partial"] and not data["complete"] and not data["interrupted"]
    assert data["skipped_folders"] == 1 and data["logical_bytes"] is None
    assert data["groups"] == 1 if command == "duplicates" else data["count"] == 3


@pytest.mark.parametrize(("command", "filters", "keys"), [
    ("duplicates", ["--min-size", "1"], ("groups", "copies", "extra_bytes", "unreadable_files")),
    ("search", ["--contains", "private"], ("count", "bytes", "contents")),
])
@pytest.mark.parametrize("during_scan", [True, False])
def test_stop_returns_unknown_counters_and_no_source_names(
        command, filters, keys, during_scan, capsys, logs, monkeypatch):
    result = scan(logs)
    result.warnings.append("private details")

    def stop(_args, cancel):
        cancel.set()
        return result, during_scan

    monkeypatch.setattr(cli, "_run_scan", stop)
    data = _summary(capsys, command, logs, *filters, code=cli.INTERRUPTED)
    assert data["interrupted"] and data["partial"] and not data["complete"] and data["warnings"] == 1
    assert all(data[key] is None for key in keys)


@pytest.mark.parametrize(("command", "args", "status"), [
    ("search", ["--name", "(a+)+", "--regex"], cli.INVALID_ARGUMENTS),
    ("search", ["--name", "private", "--contains", "private", "--kind", "folders"], cli.INVALID_ARGUMENTS),
    ("search", ["--name", "private"], cli.IO_ERROR),
    ("duplicates", ["--min-size", "private"], cli.INVALID_ARGUMENTS),
    ("duplicates", ["--min-size", "1"], cli.IO_ERROR),
])
def test_bad_queries_and_scan_errors_are_redacted(capsys, command, args, status, tmp_path):
    assert cli.main([command, str(tmp_path / "private"), *args, "--ci-summary"]) == status
    out, err = capsys.readouterr()
    assert not out and json.loads(err) == {
        "kind": "error", "reason": "invalid_arguments" if status == cli.INVALID_ARGUMENTS else "scan_failed"}


@pytest.mark.parametrize("command", ["search", "duplicates"])
def test_standalone_process_needs_no_gui_and_emits_one_record(logs, command):
    source = ("from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
              "assert not any(m.startswith(('PySide6', 'je_file_tree.gui')) for m in sys.modules); sys.exit(code)")
    cmd = [sys.executable, "-c", source, command, str(logs), "--min-size", "1", "--ci-summary"]
    process = subprocess.run(cmd, capture_output=True, timeout=60, check=False)  # noqa: S603
    assert process.returncode == cli.OK and not process.stderr and len(process.stdout.splitlines()) == 1
    assert b"private" not in process.stdout.lower() and json.loads(process.stdout)["complete"]
