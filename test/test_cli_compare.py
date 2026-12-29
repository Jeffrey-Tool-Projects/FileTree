"""Offline comparisons read only the two JSON inputs, even when the source folders no longer exist."""

import csv
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys

import pytest

from je_file_tree import cli
from je_file_tree.core import export, scan_overview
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
    assert "breakdown" not in report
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


@pytest.mark.parametrize(("kind", "paths"), [
    ("all", ["two", "one", "", "empty", "空"]), ("growth", ["one"]), ("shrink", ["two", ""]),
    ("added", ["空"]), ("removed", ["empty"]),
])
def test_kind_distinguishes_direction_from_missing_folders(pair, capsys, kind, paths):
    assert cli.main(["compare", *pair, "--kind", kind]) == cli.OK
    report = json.loads(capsys.readouterr().out)
    assert report["count"] == report["listed"] == len(paths)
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
        assert cli.main(["compare", first, last, "--breakdown"]) == cli.OK
        breakdown = json.loads(capsys.readouterr().out)
        assert breakdown["max_depth"] == 1 and breakdown["net_change"] == delta
        assert [(row["path"], row["change"]) for row in breakdown["changes"]] == [("code", delta)]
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
    target = tmp_path / "previous.csv"
    target.write_bytes(b"keep")
    for before, after in ((old, partial), (history, new), (error, new)):
        assert cli.main(["compare", before, after, "--csv", str(target)]) == cli.IO_ERROR
        captured = capsys.readouterr()
        assert not captured.out and "incomplete" in json.loads(captured.err)["reason"]
        assert target.read_bytes() == b"keep"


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


@pytest.mark.parametrize("position", ["before", "after", "baseline"])
def test_scan_input_root_refuses_other_directories_before_read_or_export(tmp_path, monkeypatch, capsys, position):
    allowed = tmp_path / "scans"
    sibling = tmp_path / "scans-old"
    allowed.mkdir()
    sibling.mkdir()
    inside = _save(allowed / "new.json", {"name": "new", "size": 1})
    outside = _save(sibling / "old.json", {"name": "old", "size": 2})
    target = tmp_path / "changes.csv"
    target.write_bytes(b"earlier report")
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(allowed))

    def read(*_args, **_kwargs):
        pytest.fail("opened a scan before checking all input paths")

    monkeypatch.setattr("je_file_tree.core.compare.open", read, raising=False)
    monkeypatch.setattr(cli, "scan", lambda *_a, **_kw: pytest.fail("started scanning"))
    args = {"before": ["compare", outside, inside], "after": ["compare", inside, outside],
            "baseline": ["scan", str(tmp_path), "--compare", outside]}
    assert cli.main([*args[position], "--csv", str(target)]) == cli.IO_ERROR
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert not captured.out and error["kind"] == "error" and "outside" in error["reason"]
    assert target.read_bytes() == b"earlier report"


@pytest.mark.parametrize("configured", [False, True])
def test_replaced_second_input_stops_the_comparison_before_writing(tmp_path, pair, monkeypatch, capsys, configured):
    if configured:
        monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(tmp_path))
    target = tmp_path / "changes.csv"
    target.write_bytes(b"earlier report")
    replacement = _save(tmp_path / "another.json", {"name": "another", "size": 1})
    read = cli.import_scan

    def replace_after_first(path, **kwargs):
        loaded = read(path, **kwargs)
        if path == pair[0]:
            os.replace(replacement, pair[1])
        return loaded

    monkeypatch.setattr(cli, "import_scan", replace_after_first)
    assert cli.main(["compare", *pair, "--csv", str(target)]) == cli.IO_ERROR
    captured = capsys.readouterr()
    assert not captured.out and "replaced" in json.loads(captured.err)["reason"]
    assert target.read_bytes() == b"earlier report"


@pytest.mark.parametrize("problem", ["missing", "directory", "oversize"])
def test_unusable_second_input_is_rejected_before_reading_the_first(tmp_path, pair, monkeypatch, capsys, problem):
    second = tmp_path / "other"
    if problem == "directory":
        second.mkdir()
    elif problem == "oversize":
        limit = Path(pair[0]).stat().st_size
        monkeypatch.setattr(scan_overview, "MAX_BYTES", limit)
        second.write_bytes(b" " * (limit + 1))
    monkeypatch.setattr(cli, "import_scan", lambda *_a, **_kw: pytest.fail("started importing"))
    assert cli.main(["compare", pair[0], str(second)]) == cli.IO_ERROR
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"


def test_scan_input_root_checks_where_a_link_points(tmp_path, monkeypatch, capsys):
    approved = tmp_path / "scans"
    approved.mkdir()
    inside = _save(approved / "first.json", {"name": "first", "size": 1})
    outside = _save(tmp_path / "other.json", {"name": "other", "size": 2})
    link = approved / "second.json"
    try:
        link.symlink_to(outside)
    except OSError as error:
        pytest.skip(str(error))
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(approved))
    assert cli.main(["compare", inside, str(link)]) == cli.IO_ERROR
    captured = capsys.readouterr()
    assert not captured.out and "outside" in json.loads(captured.err)["reason"]


@pytest.mark.parametrize("setting", ["", ".", "missing", "file"])
def test_invalid_scan_input_root_only_affects_cli_saved_inputs(tmp_path, pair, monkeypatch, capsys, setting):
    monkeypatch.chdir(tmp_path)
    configured = {"missing": str(tmp_path / "missing"), "file": pair[0]}.get(setting, setting)
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", configured)
    assert cli.main(["compare", *pair]) == cli.IO_ERROR
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert not captured.out and error["kind"] == "error" and "FILETREE_SCAN_INPUT_ROOT" in error["reason"]
    assert cli.main(["scan", str(tmp_path)]) == cli.OK
    assert scan_overview.import_scan(pair[0]).scan.size == 4096


def test_scan_input_root_allows_nested_scans_and_separate_reports(tmp_path, monkeypatch):
    approved = tmp_path / "Scans"
    nested = approved / "往年"
    nested.mkdir(parents=True)
    work = tmp_path / "work"
    work.mkdir()
    first = _save(nested / "old", {"name": "old", "size": 2})
    last = _save(approved / "new.json", {"name": "new", "size": 1})
    monkeypatch.chdir(work)
    directory = str(approved).upper() if os.name == "nt" else str(approved)
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", directory + os.sep)
    assert cli.main(["compare", os.path.relpath(first), last, "--csv", "changes.csv"]) == cli.OK
    assert (work / "changes.csv").is_file()
    assert cli.main(["scan", str(work), "--compare", first]) == cli.OK


@pytest.mark.parametrize("option", [["--limit", "0"], ["--max-depth", "-1"], ["--min-change", "NaN"],
                                    ["--kind", "invalid"], ["--gentle"]])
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


def _csv_rows(path):
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        assert next(rows) == ["path", "before_bytes", "after_bytes", "change_bytes"]
        return list(rows)


def test_csv_includes_all_matches_before_limiting_stdout(pair, tmp_path, capsys):
    args = ["compare", *pair, "--min-change", "1K", "--limit", "1"]
    assert cli.main(args) == cli.OK
    expected = capsys.readouterr()
    assert cli.main([*args, "--csv", str(tmp_path / "變化-%d-%t-%%.csv")]) == cli.OK
    assert capsys.readouterr() == expected
    (target,) = tmp_path.glob("變化-????????-??????-%.csv")
    assert _csv_rows(target) == [["two", "2048", "0", "-2048"], ["one", "2048", "3072", "1024"],
                                 ["", "4096", "3072", "-1024"]]
    assert cli.main(["compare", *pair, "--max-depth", "0", "--csv", str(target)]) == cli.OK
    assert _csv_rows(target) == [["", "4096", "3072", "-1024"]]
    assert cli.main(["compare", *pair, "--min-change", "3K", "--csv", str(target)]) == cli.OK
    assert _csv_rows(target) == []


def test_path_search_combines_with_kind_and_size_before_ranking(tmp_path, capsys):
    before = _save(tmp_path / "old.json", {"name": "old", "size": 11, "children": [
        {"name": "Straße", "size": 11, "children": [{"name": "物-old", "size": 11}]}]})
    after = _save(tmp_path / "new.json", {"name": "new", "size": 25, "children": [
        {"name": "Straße", "size": 10, "children": [
            {"name": "物-A", "size": 6}, {"name": "物-B", "size": 3}, {"name": "物-C", "size": 1}]},
        {"name": r"Straße\物", "size": 15}]})
    target = tmp_path / "results.csv"
    args = ["compare", before, after, "--breakdown", "--limit", "1", "--kind", "growth",
            "--path-contains", "STRASSE/物", "--min-change", "3"]
    assert cli.main(args) == cli.OK
    preview = capsys.readouterr()
    report = json.loads(preview.out)
    assert report["count"] == 2 and report["listed"] == 1 and report["net_change"] == 14
    assert report["changes"] == [{"path": "Straße/物-A", "before": None, "after": 6, "change": 6}]
    assert cli.main([*args, "--csv", str(target)]) == cli.OK
    assert capsys.readouterr() == preview
    assert _csv_rows(target) == [["Straße/物-A", "", "6", "6"], ["Straße/物-B", "", "3", "3"]]
    assert cli.main(["compare", before, after, "--path-contains", r"e\物"]) == cli.OK
    literal = json.loads(capsys.readouterr().out)
    assert [row["path"] for row in literal["changes"]] == [r"Straße\物"]


def test_breakdown_csv_counts_each_byte_once_and_keeps_empty_folders(pair, tmp_path, capsys):
    target = tmp_path / "changes.csv"
    args = ["compare", *pair, "--breakdown", "--limit", "1", "--csv", str(target)]
    assert cli.main(args) == cli.OK
    report = json.loads(capsys.readouterr().out)
    assert report["breakdown"] is True and report["listed"] == 1 and report["count"] == 4
    assert report["changes"] == [{"path": "two", "before": 2048, "after": 0, "change": -2048}]
    rows = _csv_rows(target)
    assert rows == [["two", "2048", "0", "-2048"], ["one", "2048", "3072", "1024"],
                    ["empty", "0", "", "0"], ["空", "", "0", "0"]]
    assert sum(int(row[-1]) for row in rows) == report["net_change"] == -1024
    assert cli.main([*args, "--min-change", "2K"]) == cli.OK
    filtered = json.loads(capsys.readouterr().out)
    assert filtered["count"] == 1 and filtered["net_change"] == -1024 and _csv_rows(target) == rows[:1]


def test_breakdown_rejects_impossible_child_totals_before_saving(pair, tmp_path, capsys):
    bad = _save(tmp_path / "bad.json", {"name": "root", "size": 5, "children": [
        {"name": "a", "size": 3}, {"name": "b", "size": 3}]})
    assert cli.main(["compare", pair[0], bad]) == cli.OK
    capsys.readouterr()
    target = tmp_path / "changes.csv"
    target.write_bytes(b"keep")
    for first, second in ((pair[0], bad), (bad, pair[0])):
        assert cli.main(["compare", first, second, "--breakdown", "--csv", str(target)]) == cli.IO_ERROR
        captured = capsys.readouterr()
        assert not captured.out and json.loads(captured.err)["kind"] == "error"
        assert target.read_bytes() == b"keep"


def test_large_ties_have_the_same_order_in_live_offline_and_csv_results(tmp_path, capsys):
    source = tmp_path / "project"
    old, new, csv_file = (tmp_path / name for name in ("old.json", "new.json", "changes.csv"))
    changes = {"zen": 4, "Beta": -4, "ALPHA": 4, "cube": -4, "large": -11, "spare": 11}
    for name in changes:
        (source / name).mkdir(parents=True)
        (source / name / "file").write_bytes(b"x" * 11)
    export_json(scan(source).root, old)
    for name, difference in changes.items():
        (source / name / "file").write_bytes(b"x" * (11 + difference))
    export_json(scan(source).root, new)
    expected = ["spare", "large", "ALPHA", "zen", "Beta", "cube"]
    for limit in (1, 3, 5, 20):
        option = ["--limit", str(limit)]
        assert cli.main(["scan", str(source), "--compare", str(old), *option]) == cli.OK
        live = json.loads(capsys.readouterr().out.splitlines()[1])
        for output in ([], ["--csv", str(csv_file)]):
            assert cli.main(["compare", str(old), str(new), *option, *output]) == cli.OK
            report = json.loads(capsys.readouterr().out)
            assert live["count"] == report["count"] == len(expected)
            assert live["changes"] == report["changes"]
            assert [row["path"] for row in report["changes"]] == expected[:limit]
        assert [row[0] for row in _csv_rows(csv_file)] == expected


def test_csv_distinguishes_missing_from_empty_and_escapes_only_paths(tmp_path, capsys):
    before = _save(tmp_path / "old.json", {"name": "old", "size": 1, "children": [{"name": " =1+1", "size": 1}]})
    after = _save(tmp_path / "new.json", {"name": "new", "size": 0, "children": [{"name": "空,\n白", "size": 0}]})
    target = tmp_path / "changes.csv"
    assert cli.main(["compare", before, after, "--csv", str(target)]) == cli.OK
    assert _csv_rows(target) == [["", "1", "0", "-1"], ["' =1+1", "1", "", "-1"], ["空,\n白", "", "0", "0"]]
    assert json.loads(capsys.readouterr().out)["changes"][1]["path"] == " =1+1"


@pytest.mark.parametrize("target", ["", ".", "..", "old.json", "./new.json"])
def test_invalid_csv_or_either_input_does_not_write_anything(pair, tmp_path, capsys, monkeypatch, target):
    monkeypatch.chdir(tmp_path)
    original = [Path(file).read_bytes() for file in pair]
    assert cli.main(["compare", *pair, "--csv", target]) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert not captured.out and error["kind"] == "error" and "--csv" in error["reason"]
    assert [Path(file).read_bytes() for file in pair] == original


def test_csv_checks_the_expanded_destination_and_platform_casing(tmp_path, pair, capsys):
    old = _save(tmp_path / "old%.json", {"name": "old", "size": 0})
    target = tmp_path / ("OLD%%.JSON" if os.name == "nt" else "old%%.json")
    assert cli.main(["compare", old, pair[1], "--csv", str(target)]) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert load_saved(old).root == "old"


@pytest.mark.parametrize("link", ["hardlink", "symlink"])
def test_csv_refuses_links_to_the_input(pair, tmp_path, capsys, link):
    target = tmp_path / "linked.csv"
    try:
        if link == "hardlink":
            target.hardlink_to(pair[0])
        else:
            target.symlink_to(pair[0])
    except OSError as error:
        pytest.skip(f"{link} unavailable: {error}")
    assert cli.main(["compare", *pair, "--csv", str(target)]) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert os.path.samefile(target, pair[0])


def test_csv_does_not_replace_an_existing_pipe(pair, tmp_path, capsys, monkeypatch):
    target = tmp_path / "stream.csv"
    if hasattr(os, "mkfifo"):
        os.mkfifo(target)
    else:
        target.touch()
        real_lstat = os.lstat

        def pipe_status(path, *args, **kwargs):
            info = real_lstat(path, *args, **kwargs)
            if os.fspath(path) == str(target):
                return os.stat_result((stat.S_IFIFO, *info[1:]))
            return info

        monkeypatch.setattr(os, "lstat", pipe_status)
    original = target.stat()
    assert cli.main(["compare", *pair, "--csv", str(target)]) == cli.INVALID_ARGUMENTS
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert os.path.samestat(original, target.stat())


def test_csv_write_failure_never_prints_a_success_record(pair, tmp_path, capsys):
    target = tmp_path / "missing" / "changes.csv"
    assert cli.main(["compare", *pair, "--csv", str(target)]) == cli.IO_ERROR
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["kind"] == "error"
    assert not target.exists()


def test_interrupt_in_the_middle_of_a_csv_preserves_the_previous_report(pair, tmp_path, monkeypatch, capsys):
    target = tmp_path / "changes.csv"
    target.write_bytes(b"previous")
    original = export.spreadsheet_text

    def interrupt(path):
        if path == "one":
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        return original(path)

    monkeypatch.setattr(export, "spreadsheet_text", interrupt)
    assert cli.main(["compare", *pair, "--csv", str(target)]) == cli.INTERRUPTED
    assert not capsys.readouterr().out
    assert target.read_bytes() == b"previous" and not list(tmp_path.glob(".file-tree-*.tmp"))
