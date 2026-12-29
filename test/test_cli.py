"""Headless console exports, comparison, coverage and documented exit codes."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from je_file_tree import cli
from je_file_tree.core import export
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.scanner import scan


def test_console_exports_unicode_paths_without_importing_qt(tmp_path: Path) -> None:
    folder = tmp_path / "資料夾"
    folder.mkdir()
    (folder / "檔案.txt").write_bytes(b"data")
    target = tmp_path / "tree.json"
    source = "from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
    source += "assert not any(m.startswith(('PySide6', 'je_file_tree.gui')) for m in sys.modules); sys.exit(code)"
    result = subprocess.run([sys.executable, "-c", source, "scan", str(folder), "--json", str(target),  # noqa: S603
                             "--folders", str(tmp_path / "folders.csv"), "--largest", str(tmp_path / "files.csv")],
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["files"] == 1 and not report["partial"]
    assert report["root"] == str(folder)
    assert report["capacity"]["status"] == "folder_only"
    assert report["capacity"]["unaccounted"] is None
    assert report["capacity"]["omitted_bytes"] is None
    assert json.loads(target.read_text(encoding="utf-8"))["root"]["size"] == 4
    with (tmp_path / "files.csv").open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.DictReader(stream))[0]["path"] == str(folder / "檔案.txt")


def test_console_comparison_prints_the_biggest_changes(tmp_path: Path, capsys) -> None:
    folder = tmp_path / "scan"
    folder.mkdir()
    (folder / "file").write_bytes(b"old")
    old = tmp_path / "old.json"
    export.export_json(scan(folder).root, old)
    (folder / "file").write_bytes(b"more data")
    assert cli.main(["scan", str(folder), "--compare", str(old)]) == cli.OK
    documents = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert documents[1]["kind"] == "changes"
    assert documents[1]["changes"][0]["change"] == 6


def test_live_filters_rank_all_csv_matches_and_only_limit_the_preview(tmp_path, sample_tree, capsys):
    photos = sample_tree / "photos"
    (photos / "older").mkdir()
    previous = photos / "older" / "file"
    previous.write_bytes(b"x" * 4096)
    old, current = tmp_path / "old.json", tmp_path / "today.json"
    export.export_json(scan(sample_tree).root, old)
    previous.write_bytes(b"")
    for name, size in (("large", 3072), ("exact", 1024), ("small", 5)):
        (photos / name).mkdir()
        (photos / name / "pic").write_bytes(b"x" * size)
    (sample_tree / "code" / "extra").write_bytes(b"x" * 5120)
    target = tmp_path / "changes-%d-%t-%%.csv"
    largest = tmp_path / "files.csv"
    args = ["scan", str(sample_tree), "--compare", str(old), "--path-contains", "PHOtOs/", "--kind", "growth",
            "--min-change", "1K", "--limit", "1", "--csv", str(target), "--largest", str(largest),
            "--max-depth", "0", "--json", str(current)]
    assert cli.main(args) == cli.OK
    summary, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["logical_bytes"] == 10221 and report["max_depth"] is None
    assert report["count"] == 2 and report["listed"] == 1
    assert report["changes"] == [{"path": "photos/large", "before": None, "after": 3072, "change": 3072}]
    (expanded,) = tmp_path.glob("changes-????????-??????-%.csv")
    with expanded.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.reader(stream)) == [
            ["path", "before_bytes", "after_bytes", "change_bytes"],
            ["photos/large", "", "3072", "3072"], ["photos/exact", "", "1024", "1024"]]
    with largest.open(encoding="utf-8-sig", newline="") as stream:
        assert [row["path"] for row in csv.DictReader(stream)] == [str(sample_tree / "code" / "extra")]
    assert json.loads(current.read_text(encoding="utf-8"))["max_depth"] == 0


@pytest.mark.parametrize(("kind", "expected"), [("removed", ["code/empty", "0", "", "0"]),
                                               ("added", ["code/new", "", "0", "0"])])
def test_partial_live_csv_includes_empty_folders_and_skips_unknown_changes(
        tmp_path, sample_tree, capsys, kind, expected):
    old, target = tmp_path / "old.json", tmp_path / "changes.csv"
    (sample_tree / "photos" / "unknown").mkdir()
    export.export_json(scan(sample_tree).root, old)
    (sample_tree / "code" / "empty").rename(sample_tree / "code" / "new")
    args = ["scan", str(sample_tree), "--compare", str(old), "--exclude", "photos",
            "--kind", kind, "--csv", str(target)]
    assert cli.main(args) == cli.INCOMPLETE
    summary, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["partial"] and report["partial"] and report["count"] == 1
    assert report["changes"][0]["path"] == expected[0]
    with target.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.reader(stream))[1:] == [expected]


@pytest.mark.parametrize("option", ["--folders", "--largest", "--json", "--csv", "--treemap", "--file-types",
                                    "--html", "--folder-page", "--excel"])
def test_live_comparison_rejects_input_collisions_before_scanning(tmp_path, sample_tree, monkeypatch, capsys, option):
    old = tmp_path / "old%.json"
    export.export_json(scan(sample_tree).root, old)
    original = old.read_bytes()
    report = tmp_path / "side.csv"
    report.write_bytes(b"previous")
    side = "--largest" if option == "--folders" else "--folders"
    monkeypatch.setattr(cli, "_run_scan", lambda *_: pytest.fail("invalid destination reached the scanner"))
    args = ["scan", str(sample_tree), "--compare", str(old), side, str(report), option, str(tmp_path / "old%%.json")]
    assert cli.main(args) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert not captured.out and error["kind"] == "error"
    assert option in error["reason"] and "--compare" in error["reason"] and "different file" in error["reason"]
    assert side not in error["reason"] and str(old) not in error["reason"]
    assert old.read_bytes() == original and report.read_bytes() == b"previous"


@pytest.mark.parametrize("link", ["hardlink", "symlink"])
def test_live_comparison_keeps_the_input_and_its_links_for_combined_scans(tmp_path, sample_tree, capsys, link):
    other = tmp_path / "other"
    other.mkdir()
    old = tmp_path / "old.json"
    export.export_json(scan_roots([sample_tree, other]).root, old)
    original = old.read_bytes()
    target = tmp_path / "report.csv"
    try:
        if link == "hardlink":
            target.hardlink_to(old)
        else:
            target.symlink_to(old)
    except OSError as error:
        pytest.skip(f"{link} unavailable: {error}")
    args = ["scan", str(sample_tree), "--also", str(other), "--compare", str(old), "--largest", str(target)]
    assert cli.main(args) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert target.samefile(old) and old.read_bytes() == original


def test_live_comparison_allows_other_reports_only_after_reading_the_input(tmp_path, sample_tree, capsys):
    old = tmp_path / "old.json"
    report = tmp_path / "folders.csv"
    report.write_bytes(b"previous")
    args = ["scan", str(sample_tree), "--compare", str(old), "--folders", str(report)]
    assert cli.main(args) == cli.IO_ERROR
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert report.read_bytes() == b"previous"
    export.export_json(scan(sample_tree).root, old)
    assert cli.main(args) == cli.OK
    assert not capsys.readouterr().err
    assert report.read_bytes().startswith(b"\xef\xbb\xbfpath,")


def test_live_comparison_reports_the_saved_depth(tmp_path, sample_tree, capsys):
    old = tmp_path / "short.json"
    export.export_json(scan(sample_tree).root, old, 1)
    assert cli.main(["scan", str(sample_tree), "--compare", str(old)]) == cli.OK
    report = json.loads(capsys.readouterr().out.splitlines()[1])
    assert report["changes"] == [] and report["max_depth"] == 1


def test_explicit_paths_outside_invocation_directory_preserve_unselected_sources(tmp_path, monkeypatch, capsys):
    invocation, source, reports = (tmp_path / name for name in ("invocation", "source", "reports"))
    for folder in (invocation, source, reports):
        folder.mkdir()
    selected, unselected = source / "選取.txt", tmp_path / "unselected.txt"
    selected.write_bytes(b"old")
    unselected.write_bytes(b"unselected source must remain intact")
    export.export_json(scan(source).root, reports / "baseline.json")
    selected.write_bytes(b"current selected data")
    identity = selected.stat().st_ino
    baseline = (reports / "baseline.json").read_bytes()
    monkeypatch.chdir(invocation)
    assert cli.main(["scan", "../source", "--compare", "../reports/baseline.json",
                     "--json", "../reports/current.json"]) == cli.OK
    output = capsys.readouterr().out
    documents = [json.loads(line) for line in output.splitlines()]
    assert documents[0]["root"] == str(source) and documents[0]["files"] == 1
    assert documents[1]["changes"][0]["change"] == len(b"current selected data") - len(b"old")
    assert "unselected.txt" not in output
    assert selected.read_bytes() == b"current selected data" and selected.stat().st_ino == identity
    assert unselected.read_bytes() == b"unselected source must remain intact"
    assert (reports / "baseline.json").read_bytes() == baseline
    assert set(path.name for path in reports.iterdir()) == {"baseline.json", "current.json"}
    assert list(invocation.iterdir()) == []


def test_exclusions_produce_partial_coverage_and_exit_one(tmp_path: Path, capsys) -> None:
    (tmp_path / "skipped").mkdir()
    assert cli.main(["scan", str(tmp_path), "--exclude", "skipped"]) == cli.INCOMPLETE
    report = json.loads(capsys.readouterr().out)
    assert report["partial"] and report["coverage"]["skipped_folders"] == 1
    assert report["coverage"]["omitted_bytes"] is None


def test_invalid_scan_or_compare_and_export_failure_return_three(tmp_path: Path, capsys) -> None:
    assert cli.main(["scan", str(tmp_path / "missing")]) == cli.IO_ERROR
    assert json.loads(capsys.readouterr().err)["kind"] == "error"
    (tmp_path / "invalid.json").write_text("{}", encoding="utf-8")
    assert cli.main(["scan", str(tmp_path), "--compare", str(tmp_path / "invalid.json")]) == cli.IO_ERROR
    assert cli.main(["scan", str(tmp_path), "--json", str(tmp_path / "missing" / "tree.json")]) == cli.IO_ERROR


@pytest.mark.parametrize("command", ["scan", "compare"])
def test_comparison_help_explains_which_files_to_save_separately(command, capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "58")
    with pytest.raises(SystemExit) as result:
        cli.main([command, "--help"])
    assert result.value.code == cli.OK
    output = capsys.readouterr().out
    help_text = " ".join(output.split())
    assert "regardless of --limit" in help_text
    assert "FILETREE_SCAN_INPUT_ROOT" in help_text and "absolute" in help_text
    if command == "scan":
        example = "je-file-tree-cli scan data --compare old.json --json today.json --csv changes.csv"
        assert example in output.splitlines()
        assert "--largest and listed changes" in help_text
    else:
        assert "complete" in help_text and "separate" in help_text


def test_invalid_arguments_exit_two() -> None:
    for arguments in (["scan", ".", "--workers", "0"], ["scan", ".", "--limit", "-1"], []):
        with pytest.raises(SystemExit) as error:
            cli.main(arguments)
        assert error.value.code == cli.INVALID_ARGUMENTS


@pytest.mark.parametrize("args", [
    ["--kind", "all"], ["--min-change", "0"], ["--path-contains", ""], ["--csv", "report"], ["--csv", ""],
    ["--compare", "old.json", "--csv", "report", "--json", "./report"],
    ["--compare", "old.json", "--csv", ""],
    ["--folders", "report", "--json", "./report"],
    ["--largest", "report", "--folders", "report"],
    ["--folders", "report", "--json", ".."],
    pytest.param(["--folders", "report", "--json", "report."],
                 marks=pytest.mark.skipif(os.name != "nt", reason="Windows filename alias")),
    ["--largest", ""], ["--also", ""], ["--workers", "33"], ["--also", "."] * 256,
])
def test_invalid_scan_options_leave_outputs_untouched(tmp_path, monkeypatch, capsys, args):
    monkeypatch.chdir(tmp_path)
    report = tmp_path / "report"
    report.write_bytes(b"previous")
    monkeypatch.setattr(cli, "_run_scan", lambda *_: pytest.fail("invalid options reached the scanner"))
    assert cli.main(["scan", ".", *args]) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert report.read_bytes() == b"previous"


def test_cancelled_scan_exports_a_partial_snapshot_and_returns_130(tmp_path: Path, monkeypatch, capsys) -> None:
    original = cli.scan

    def cancelled(path, **kwargs):
        event = threading.Event()
        event.set()
        kwargs["cancel"] = event
        return original(path, **kwargs)

    monkeypatch.setattr(cli, "scan", cancelled)
    target = tmp_path / "partial.json"
    assert cli.main(["scan", str(tmp_path), "--json", str(target)]) == cli.INTERRUPTED
    report = json.loads(capsys.readouterr().out)
    assert report["partial"] and report["interrupted"]
    assert json.loads(target.read_text(encoding="utf-8"))["root"]["error"]


def test_export_names_take_the_date_and_time_placeholders(tmp_path: Path, monkeypatch, capsys) -> None:
    from datetime import datetime
    when = datetime(2026, 12, 18, 9, 5, 7)
    assert cli.expand_name("scan_%d_%t.csv", when) == "scan_20261218_090507.csv"
    assert cli.expand_name("100%%_%x_%d", when) == "100%_%x_20261218"
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "file.txt").write_bytes(b"x")

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return when

    monkeypatch.setattr(cli, "datetime", Clock)
    target = tmp_path / "out_%d_%t.csv"
    assert cli.main(["scan", str(tmp_path / "data"), "--folders", str(target)]) == 0
    capsys.readouterr()
    assert [path.name for path in tmp_path.glob("out_*")] == ["out_20261218_090507.csv"]
