"""Offline comparisons read only the two JSON inputs, even when the source folders no longer exist."""

import json
import signal
import subprocess
import sys

import pytest

from je_file_tree import cli
from je_file_tree.core import scan_overview
from je_file_tree.core.compare import SavedScanError, load_saved
from je_file_tree.core.export import JSON_FORMAT, export_json
from je_file_tree.core.scanner import scan


def _save(target, root, **metadata):
    document = {"format": JSON_FORMAT, "saved": target.stem, "root": root, **metadata}
    target.write_text(json.dumps(document), encoding="utf-8")
    return str(target)


@pytest.fixture
def pair(tmp_path):
    before = _save(tmp_path / "old.json", {"name": "offline-old", "size": 4096, "children": [
        {"name": "one", "size": 2048}, {"name": "two", "size": 2048}, {"name": "empty", "size": 0}]})
    after = _save(tmp_path / "new.json", {"name": "offline-new", "size": 3072, "children": [
        {"name": "one", "size": 3072}, {"name": "two", "size": 0}, {"name": "空", "size": 0}]})
    return before, after


def test_offline_compare_prints_one_report_without_qt_or_a_live_root(pair):
    source = ("from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
              "assert not any(m.startswith(('PySide6', 'je_file_tree.gui')) for m in sys.modules); sys.exit(code)")
    result = subprocess.run([sys.executable, "-c", source, "compare", *pair],  # noqa: S603
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == cli.OK and not result.stderr
    report = json.loads(result.stdout)
    assert report["format"] == "file-tree-cli/1" and report["kind"] == "changes"
    assert (report["before_root"], report["after_root"]) == ("offline-old", "offline-new")
    assert (report["saved"], report["current"]) == ("old", "new")
    assert (report["before_bytes"], report["after_bytes"], report["net_change"]) == (4096, 3072, -1024)
    assert report["count"] == report["listed"] == 5 and report["max_depth"] is None
    assert report["changes"] == [
        {"path": "two", "before": 2048, "after": 0, "change": -2048},
        {"path": "one", "before": 2048, "after": 3072, "change": 1024},
        {"path": "", "before": 4096, "after": 3072, "change": -1024},
        {"path": "empty", "before": 0, "after": None, "change": 0},
        {"path": "空", "before": None, "after": 0, "change": 0},
    ]


@pytest.mark.parametrize(("threshold", "count", "paths"), [("1KiB", 3, ["two"]), ("3K", 0, [])])
def test_threshold_counts_all_matching_folders_before_limiting(pair, capsys, threshold, count, paths):
    assert cli.main(["compare", *pair, "--min-change", threshold, "--limit", "1"]) == cli.OK
    report = json.loads(capsys.readouterr().out)
    assert report["count"] == count and report["listed"] == len(paths)
    assert [row["path"] for row in report["changes"]] == paths
    assert report["net_change"] == -1024


def test_shared_depth_applies_in_both_directions_and_can_be_lowered(sample_tree, tmp_path, capsys):
    short, full = str(tmp_path / "short.json"), str(tmp_path / "full.json")
    export_json(scan(sample_tree).root, short, 1)
    (sample_tree / "code" / "empty" / "file").write_bytes(b"abc")
    export_json(scan(sample_tree).root, full)
    for first, last, delta in ((short, full, 3), (full, short, -3)):
        assert cli.main(["compare", first, last, "--max-depth", "2"]) == cli.OK
        report = json.loads(capsys.readouterr().out)
        assert report["max_depth"] == 1
        assert [(row["path"], row["change"]) for row in report["changes"]] == [("", delta), ("code", delta)]
    assert cli.main(["compare", full, short, "--max-depth", "0"]) == cli.OK
    report = json.loads(capsys.readouterr().out)
    assert report["max_depth"] == 0 and [row["path"] for row in report["changes"]] == [""]


@pytest.mark.parametrize("metadata", [{"partial": 1}, {"partial": "false"}, {"partial": None},
                                     {"history": {"incomplete": "false"}}])
def test_non_boolean_coverage_is_not_silently_accepted(tmp_path, metadata):
    bad = _save(tmp_path / "bad.json", {"name": "root", "size": 0}, **metadata)
    with pytest.raises(SavedScanError):
        load_saved(bad)


def test_incomplete_inputs_never_report_missing_folders_as_deletions(tmp_path, pair, capsys):
    old, new = pair
    root = {"name": "elsewhere", "size": 0}
    partial = _save(tmp_path / "partial.json", root, partial=True)
    history = _save(tmp_path / "history.json", root, history={"incomplete": True})
    root["children"] = [{"name": "unknown", "size": 0, "error": "unreadable"}]
    error = _save(tmp_path / "error.json", root, partial=False)
    for before, after in ((old, partial), (history, new), (error, new)):
        assert cli.main(["compare", before, after]) == cli.IO_ERROR
        captured = capsys.readouterr()
        assert not captured.out and "incomplete" in json.loads(captured.err)["reason"]


def test_shallow_export_retains_coverage_below_the_cutoff(sample_tree, tmp_path, capsys):
    target = str(tmp_path / "truncated.json")
    assert cli.main(["scan", str(sample_tree), "--exclude", "code", "--max-depth", "0",
                     "--json", target]) == cli.INCOMPLETE
    capsys.readouterr()
    assert load_saved(target).partial
    assert cli.main(["compare", target, target]) == cli.IO_ERROR
    assert not capsys.readouterr().out


def test_missing_malformed_and_oversized_inputs_produce_only_an_error(tmp_path, pair, capsys, monkeypatch):
    invalid = tmp_path / "bad.json"
    invalid.write_text("{}", encoding="utf-8")
    for path in (tmp_path / "missing.json", invalid):
        assert cli.main(["compare", pair[0], str(path)]) == cli.IO_ERROR
        captured = capsys.readouterr()
        assert not captured.out and json.loads(captured.err)["kind"] == "error"
    monkeypatch.setattr(scan_overview, "MAX_BYTES", 1)
    assert cli.main(["compare", *pair]) == cli.IO_ERROR
    assert not capsys.readouterr().out


@pytest.mark.parametrize("option", [["--limit", "0"], ["--max-depth", "-1"], ["--min-change", "NaN"], ["--gentle"]])
def test_invalid_comparison_arguments_exit_two(pair, option):
    with pytest.raises(SystemExit) as error:
        cli.main(["compare", *pair, *option])
    assert error.value.code == cli.INVALID_ARGUMENTS


def test_interrupt_during_offline_read_prints_no_report(pair, monkeypatch, capsys):
    previous = signal.getsignal(signal.SIGINT)
    original = scan_overview.load_saved

    def interrupt(path, **kwargs):
        signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        return original(path, **kwargs)

    monkeypatch.setattr(scan_overview, "load_saved", interrupt)
    assert cli.main(["compare", *pair]) == cli.INTERRUPTED
    assert not capsys.readouterr().out
    assert signal.getsignal(signal.SIGINT) == previous
