"""The same complete-scope growth limits apply to saved and live comparisons."""

import json
import random
import threading

import pytest

from conftest import make_tree
from je_file_tree import cli
from je_file_tree.core import growth, pacing
from je_file_tree.core.compare import (ComparisonCancelledError, SavedFolder, SavedScan, compare, compare_saved,
                                       load_saved)
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.export import export_json
from je_file_tree.core.growth import GrowthCheck, GrowthRule, GrowthSummary, check_growth, summarize_growth
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.node import PACE_EVERY, Node
from je_file_tree.core.scanner import ScanOptions, scan


@pytest.fixture
def builds(tmp_path):
    old, new = tmp_path / "before", tmp_path / "after"
    old.mkdir()
    new.mkdir()
    make_tree(old, {"dist": {"assets": {"lib.js": b""}}, "logs": {"old": b"x" * 8192},
                    "移除": {"old": b"x"}, "empty": {}, "with=equals": {}})
    make_tree(new, {"dist": {"assets": {"lib.js": b"x" * 4096}}, "logs": {"new": b"x" * 1024},
                    "新增": {"file": b"x"}, "empty": {}, "with=equals": {"data": b"123"}})
    first, second = tmp_path / "old.json", tmp_path / "new.json"
    export_json(scan(old).root, first)
    export_json(scan(new).root, second)
    return first, second, new


def _run(capsys, *args):
    code = cli.main([str(arg) for arg in args])
    result = capsys.readouterr()
    return code, [json.loads(line) for line in result.out.splitlines()], result.err


def _arguments(builds, live):
    first, second, new = builds
    return ("scan", new, "--compare", first) if live else ("compare", first, second)


def test_summary_keeps_unknown_and_verified_zero_apart():
    partial = GrowthCheck("missing", 4, None, None, None, None, "missing")
    within = GrowthCheck("", 6, 10, 9, -1, 0, None)
    exceeded = GrowthCheck("out", 3, 10, 18, 8, 5, None)
    assert summarize_growth(()) == GrowthSummary(0, 0, 0, None)
    assert summarize_growth((partial,)) == GrowthSummary(1, 0, 1, None)
    assert summarize_growth((within, partial)) == GrowthSummary(2, 0, 1, 0)
    mixed = summarize_growth((within, exceeded, partial))
    assert mixed == GrowthSummary(3, 1, 1, 5) and mixed.within == 1


def test_a_cancelled_summary_is_never_partially_reported(monkeypatch):
    check = GrowthCheck("dist", 42, 92, 312, 220, 178, None)
    cancel = threading.Event()
    monkeypatch.setattr(pacing, "give_way", cancel.set)
    with pytest.raises(ComparisonCancelledError):
        summarize_growth((check,) * (PACE_EVERY + 1), cancel=cancel)
    with pytest.raises(ComparisonCancelledError):
        summarize_growth((), cancel=cancel)


@pytest.mark.parametrize("live", [True, False])
@pytest.mark.parametrize(("limit", "code", "excess"), [("3KB", 4, 1024), ("4KiB", 0, 0), ("0", 4, 4096)])
def test_folder_growth_survives_net_shrinkage_and_hidden_changes(builds, capsys, live, limit, code, excess):
    options = ("--change-depth" if live else "--max-depth", "0", "--kind", "growth", "--limit", "1",
               "--path-contains", "unrelated", "--breakdown", "--min-change", "1GB")
    status, documents, err = _run(capsys, *_arguments(builds, live), *options, "--max-growth", "0",
                                  "--growth-budget", f"dist={limit}", "--growth-budget", "dist\\assets=4K")
    assert status == code and not err
    report = documents[-1]
    assert not report["changes"] and report["max_depth"] == 0 and report["breakdown"]
    result = report["growth_budget"]
    assert result["over"] == bool(excess) and not result["unknown"]
    total, output, assets = result["budgets"]
    assert total["path"] == "" and total["change"] == -3069 and total["over_by"] == 0
    assert (output["path"], output["before_bytes"], output["after_bytes"]) == ("dist", 0, 4096)
    assert output["change"] == 4096 and output["over_by"] == excess and not output["reason"]
    assert assets["path"] == "dist/assets" and assets["change"] == 4096


@pytest.mark.parametrize("live", [True, False])
def test_growth_of_added_removed_empty_and_missing_folders(builds, capsys, live):
    args = _arguments(builds, live)
    status, documents, _err = _run(capsys, *args, "--growth-budget", "移除=0", "--growth-budget", "新增=1",
                                   "--growth-budget", "empty=0", "--growth-budget", "./with=equals/=3",
                                   "--growth-budget", "missing/subdir=2")
    assert status == cli.INCOMPLETE
    results = documents[-1]["growth_budget"]
    assert not results["over"] and results["unknown"]
    removed, added, empty, equal, missing = results["budgets"]
    assert (removed["before_bytes"], removed["after_bytes"], removed["change"]) == (1, None, -1)
    assert (added["before_bytes"], added["after_bytes"], added["change"]) == (None, 1, 1)
    assert empty["change"] == 0 and not empty["reason"] and equal["change"] == 3
    assert missing["change"] is missing["over_by"] is None and missing["reason"] == "missing"


def test_whole_scan_limit_is_independent_of_breakdown_and_csv(builds, capsys, tmp_path):
    first, second, _new = builds
    csv = tmp_path / "changes.csv"
    status, (document,), err = _run(capsys, "compare", second, first, "--csv", csv, "--max-growth", "3K",
                                    "--breakdown", "--limit", "1")
    assert status == cli.OK and not err and document["listed"] == 1
    assert document["growth_budget"]["budgets"][0]["change"] == 3069
    assert len(csv.read_text(encoding="utf-8-sig").splitlines()) == document["count"] + 1
    assert _run(capsys, "compare", second, first, "--max-growth", "3068")[0] == cli.OVER_BUDGET


@pytest.mark.parametrize("live", [True, False])
def test_export_depth_is_not_the_display_depth_or_a_zero_byte_baseline(tmp_path, builds, capsys, live):
    first, second, new = builds
    shallow = tmp_path / "shallow.json"
    export_json(scan(new).root, shallow, 1)
    status, docs, _err = _run(capsys, *_arguments((shallow, second, new), live), "--growth-budget", "dist/assets=0")
    row, = docs[-1]["growth_budget"]["budgets"]
    assert status == cli.INCOMPLETE and row["reason"] == "before_depth_limit" and row["change"] is None
    if not live:
        status, docs, _err = _run(capsys, "compare", first, shallow, "--growth-budget", "dist/assets=0")
        assert status == cli.INCOMPLETE and docs[-1]["growth_budget"]["budgets"][0]["reason"] == "after_depth_limit"


def test_live_partial_scans_do_not_pass_or_report_unknown_data_as_growth(builds, capsys, tmp_path):
    first, _second, new = builds
    status, (_, document), _err = _run(capsys, *_arguments(builds, True), "--exclude", "assets", "--breakdown",
                                       "--max-growth", "0", "--growth-budget", "dist/assets/below=2K",
                                       "--growth-budget", "logs=0")
    assert status == cli.INCOMPLETE and document["partial"]
    root, branch, known = document["growth_budget"]["budgets"]
    assert root["change"] is branch["change"] is None
    assert root["reason"] == branch["reason"] == "after_incomplete" and known["change"] == -7168
    assert not any(row["path"].startswith("dist") for row in document["changes"])
    partial = tmp_path / "partial.json"
    export_json(scan(new, options=ScanOptions(exclude=("logs",))).root, partial, partial=True)
    status, (_, report), _err = _run(capsys, "scan", new, "--compare", partial, "--max-growth", 0)
    assert status == cli.INCOMPLETE and report["growth_budget"]["budgets"][0]["reason"] == "before_incomplete"
    check, = check_growth(load_saved(first), scan(new).root, [GrowthRule("dist", 1)], interrupted=True)
    assert check.change is None and check.reason == "after_interrupted"


@pytest.mark.parametrize("text", ["=", "=1", "dist", "dist=-1", "/abs=5", r"C:\out=2", "../a=2", "a/../b=2",
                                  "a/./b=2", "//host/share=1", "dist=0.5"])
def test_unusable_growth_arguments_fail_during_parsing(text):
    with pytest.raises(SystemExit) as stopped:
        cli.main(["compare", "old.json", "new.json", "--growth-budget", text])
    assert stopped.value.code == cli.INVALID_ARGUMENTS


@pytest.mark.parametrize("options", [("--max-growth", "0"), ("--growth-budget", "dist=1"), ("--change-depth", "0"),
                                      ("--breakdown",), ("--compare", "a", "--max-growth", "0", "--max-growth", "2"),
                                      ("--compare", "a", "--growth-budget", "a/=1", "--growth-budget", "a=2"),
                                      ("--compare", "a", "--also", "b", "--growth-budget", "foo=1")])
def test_invalid_live_options_fail_before_scanning_or_writing(options, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_run_scan", lambda *_args: pytest.fail("invalid scan"))
    report = tmp_path / "report.json"
    status, docs, error = _run(capsys, "scan", tmp_path, "--json", report, *options)
    assert status == cli.INVALID_ARGUMENTS and not docs and "error" in error and not report.exists()


def test_multi_root_checks_are_scoped_to_the_combined_total(builds, tmp_path, capsys):
    _first, _second, new = builds
    other = tmp_path / "other"
    other.mkdir()
    old, current = tmp_path / "combined.json", tmp_path / "combined2.json"
    export_json(scan_roots([new, other]).root, old)
    (other / "new").write_bytes(b"growth")
    code, docs, _err = _run(capsys, "scan", new, "--also", other, "--compare", old, "--max-growth", "5",
                             "--json", current, "--breakdown")
    assert code == cli.OVER_BUDGET and docs[-1]["growth_budget"]["budgets"][0]["change"] == 6
    assert sum(row["change"] for row in docs[-1]["changes"]) == 6
    assert _run(capsys, "compare", old, current, "--max-growth", "6")[0] == cli.OK
    assert _run(capsys, "compare", old, current, "--growth-budget", "logs=5")[0] == cli.INVALID_ARGUMENTS


def test_live_and_offline_changes_match_at_every_cutoff_including_nested_additions_and_removals(tmp_path):
    rng = random.Random(31)  # noqa: S311 - repeatable fixture sizes
    saved = []
    for build in ("first", "last"):
        root = tmp_path / build
        for index in range(60):
            if rng.randrange(3):
                parent = root / f"module-{index % 4}" / f"branch-{index % 8}" / f"output-{index}"
                parent.mkdir(parents=True)
                (parent / "payload").write_bytes(b"x" * rng.randrange(100))
        live = scan(root).root
        file = tmp_path / f"{build}.json"
        export_json(live, file)
        saved.append(load_saved(file))
    for depth in (None, 0, 1, 2, 3, 4):
        for breakdown in (False, True):
            actual = compare(live, saved[0], max_depth=depth, breakdown=breakdown)
            expected = compare_saved(*saved, max_depth=depth, breakdown=breakdown)
            assert [(c.path, c.before, c.after) for c in actual] == [(c.path, c.before, c.after) for c in expected]
            if breakdown:
                assert sum(change.change for change in actual) == live.size - saved[0].size


def test_growth_check_reuses_coverage_and_never_reads_disk(builds, monkeypatch):
    first, _second, new = builds
    earlier, current = load_saved(first), scan(new).root
    coverage = coverage_of(current)
    monkeypatch.setattr("je_file_tree.core.growth.coverage_of", lambda *_a, **_k: pytest.fail("repeated coverage"))
    monkeypatch.setattr("os.scandir", lambda *_a: pytest.fail("live filesystem read"))
    rules = [GrowthRule("", 0), GrowthRule("dist", 1)]
    checks = check_growth(earlier, current, rules, coverage=coverage)
    assert checks[0].over_by == 0 and checks[1].over_by == 4095
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ComparisonCancelledError):
        check_growth(earlier, current, rules, coverage=coverage, cancel=cancel)


@pytest.mark.parametrize(("stage", "visits"), [("folder_key", 1), ("_saved", 2), ("_check_growth", 1)])
@pytest.mark.parametrize("count", [1, PACE_EVERY * 4])
def test_limit_cancellation_during_each_pass_discards_even_the_final_result(monkeypatch, stage, visits, count):
    cancel = threading.Event()
    calls = 0
    original = getattr(growth, stage)

    def stopping(*args):
        nonlocal calls
        calls += 1
        cancel.set()
        return original(*args)

    saved = SavedScan("base", "", {"": SavedFolder("", 0)})
    rules = [GrowthRule(f"dist-{i}", i) for i in range(count)]
    monkeypatch.setattr(growth, stage, stopping)
    with pytest.raises(ComparisonCancelledError):
        check_growth(saved, saved, rules, cancel=cancel)
    assert 1 <= calls <= PACE_EVERY * visits


@pytest.mark.parametrize("mode", ["limits", "changes", "breakdown"])
def test_comparison_stops_at_a_batch_boundary_within_one_wide_directory(mode, monkeypatch):
    root = Node("today", True, children=[Node(str(i), False, 1) for i in range(PACE_EVERY * 3)])
    coverage = coverage_of(root)
    baseline = SavedScan("base", "", {"": SavedFolder("", 0)})
    cancel = threading.Event()
    monkeypatch.setattr(pacing, "give_way", cancel.set)
    with pytest.raises(ComparisonCancelledError):
        if mode == "limits":
            check_growth(baseline, root, [GrowthRule("dist", 0)], coverage=coverage, cancel=cancel)
        else:
            compare(root, baseline, coverage=coverage, cancel=cancel, breakdown=mode == "breakdown")
    assert cancel.is_set()


def test_live_growth_does_not_treat_links_or_files_replacing_a_folder_as_confirmed_shrinkage(builds):
    first, _second, new = builds
    earlier, current = load_saved(first), scan(new).root
    link = next(child for child in current.children if child.name == "dist")
    link.is_link = True
    file = next(child for child in current.children if child.name == "logs")
    file.is_dir = False
    rules = [GrowthRule(path, 0) for path in ("dist", "logs", "dist/assets", "empty", "logs/old", "with=equals")]
    checks = check_growth(earlier, current, rules)
    assert [row.reason for row in checks] == [
        "after_linked", "after_not_folder", "after_linked", None, "after_not_folder", None]
    assert [row.change for row in checks] == [None, None, None, 0, None, 3]
    assert all(row.after_bytes is row.over_by is None for row in checks if row.reason)


def test_a_replaced_output_folder_is_reported_by_the_cli_and_html(tmp_path, builds, capsys):
    first, _second, new = builds
    (new / "replacement").write_bytes(b"non-folder")
    target = tmp_path / "changes.html"
    code, documents, errors = _run(capsys, "scan", new, "--compare", first, "--growth-budget", "replacement=20",
                                   "--changes-html", target)
    check, = documents[-1]["growth_budget"]["budgets"]
    assert not errors and code == cli.INCOMPLETE and check["reason"] == "after_not_folder"
    assert "not a folder" in target.read_text("utf-8")


def test_many_rules_share_a_deep_prefix_without_recursive_calls():
    depth = 2600
    root = node = Node("workspace", True, children=[], size=5)
    for _ in range(depth):
        child = Node("obj", True, size=5, parent=node, children=[])
        node.children.append(child)
        node = child
    node.children.append(Node("lib", True, size=5, parent=node, children=[]))
    prefix = "/".join(["obj"] * depth)
    earlier = SavedScan("old", "", {"": SavedFolder("", 0)})
    rules = [GrowthRule(path, 0) for path in (prefix, prefix + "/lib", "", prefix + "/missing/deeper")]
    checks = check_growth(earlier, root, rules)
    assert [row.change for row in checks] == [5, 5, 5, None]
    assert checks[-1].reason == "missing"


def test_missing_descendants_of_unreadable_folders_remain_unknown(builds):
    first, _second, new = builds
    earlier, current = load_saved(first), scan(new).root
    blocked = next(child for child in current.children if child.name == "dist")
    blocked.error = "unavailable"
    blocked.children.clear()
    rules = [GrowthRule(path, 0) for path in ("dist/assets/nested", "dist/assets", "dist", "logs")]
    checks = check_growth(earlier, current, rules)
    assert [row.reason for row in checks] == ["after_incomplete"] * 3 + [None]
    assert checks[-1].change == -7168
