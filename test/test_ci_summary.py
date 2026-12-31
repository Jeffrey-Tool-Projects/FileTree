"""Build logs expose only the requested numeric summary. File reports keep their own output contracts."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from test_growth import builds as builds  # noqa: PLC0414 - shared snapshot and live scan fixture
from je_file_tree import cli
from je_file_tree.core.compare import load_saved
from je_file_tree.core.scanner import scan


def _summary(capsys, *args):
    code = cli.main([*map(str, args), "--ci-summary"])
    captured = capsys.readouterr()
    assert not captured.err and len(captured.out.splitlines()) == 1
    return code, json.loads(captured.out)


def test_baseline_then_live_comparison_do_not_log_names_or_lose_snapshot_data(tmp_path, monkeypatch, capsys):
    root, before, after = tmp_path / "private-workspace", tmp_path / "before.json", tmp_path / "after.json"
    target = root / "private-dist"
    target.mkdir(parents=True)
    (target / "bundle.dat").write_bytes(b"abc")
    monkeypatch.setattr(cli, "_summary", lambda *_: pytest.fail("computed the detailed scan ledger"))
    code, doc = _summary(capsys, "scan", root, "--json", before)
    assert code == cli.OK
    assert doc == {"format": "file-tree-cli/1", "kind": "scan_summary", "partial": False, "interrupted": False,
                   "logical_bytes": 3, "known_bytes": 3, "files": 1, "folders": 1, "errors": 0, "warnings": 0,
                   "skipped_folders": 0, "inaccessible_folders": 0, "pending_folders": 0}
    baseline = before.read_bytes()
    assert "private-dist" in load_saved(before).folders
    (target / "bundle.dat").write_bytes(b"abcd")
    code, doc = _summary(capsys, "scan", root, "--compare", before, "--json", after, "--growth-budget",
                         "private-dist=0")
    assert code == 4 and doc["kind"] == "comparison_summary" and doc["net_change"] == 1
    assert doc["growth_budget"]["exceeded"] == 1 and "private" not in json.dumps(doc)
    assert load_saved(after).size == 4 and before.read_bytes() == baseline


def test_documented_build_steps_agree_when_replayed_from_both_snapshots(tmp_path, monkeypatch, capsys):
    guide = Path(__file__).resolve().parents[1] / "docs/guide.md"
    commands = [line.split()[1:] for line in guide.read_text("utf-8").splitlines()
                if line.startswith(("je-file-tree-cli scan ", "je-file-tree-cli compare "))
                and "--ci-summary" in line and "--inventories" not in line]
    replay, first, second = commands
    monkeypatch.chdir(tmp_path)
    dist = tmp_path / "private project" / "dist"
    dist.mkdir(parents=True)
    for command in (first, second):
        command[command.index(r"D:\Dev\app")] = str(dist.parent)
    assert cli.main(first) == cli.OK
    assert json.loads(capsys.readouterr().out)["logical_bytes"] == 0
    (dist / "private.js").write_bytes(b"abcd")
    assert cli.main(second) == cli.OK
    live = capsys.readouterr()
    assert not live.err and json.loads(live.out)["net_change"] == 4
    shared = tmp_path / "changes-shared.html"
    html = shared.read_bytes()
    assert b"private" not in html and b">dist<" not in html
    assert cli.main(replay) == cli.OK
    assert capsys.readouterr() == live
    assert shared.read_bytes() == html


def test_combined_and_empty_baselines_distinguish_measured_zero_from_missing(tmp_path, capsys):
    one, two = tmp_path / "private-1", tmp_path / "private-2"
    one.mkdir()
    two.mkdir()
    code, doc = _summary(capsys, "scan", one, "--also", two)
    assert code == cli.OK and doc["logical_bytes"] == doc["known_bytes"] == 0
    assert not doc["partial"] and "private" not in json.dumps(doc)


def test_exclusions_report_known_bytes_separately_from_unknown_totals(tmp_path, capsys):
    (tmp_path / "private-folder").mkdir()
    (tmp_path / "private-file").write_bytes(b"known")
    code, doc = _summary(capsys, "scan", tmp_path, "--exclude", "private-folder")
    assert code == cli.INCOMPLETE and doc["partial"] and not doc["interrupted"]
    assert doc["skipped_folders"] == 1 and doc["known_bytes"] == 5
    assert doc["logical_bytes"] is doc["files"] is doc["folders"] is None
    assert "private" not in json.dumps(doc)


@pytest.mark.parametrize("interrupted", [True, False])
def test_partial_baseline_counts_errors_and_warnings_without_their_text(tmp_path, monkeypatch, capsys, interrupted):
    result = scan(tmp_path)
    result.root.error = "private error"
    result.errors.append(("private-file", "private error"))
    result.warnings.append("private details")
    monkeypatch.setattr(cli, "_run_scan", lambda *_: (result, interrupted))
    target = tmp_path / "private.json"
    code, doc = _summary(capsys, "scan", tmp_path, "--json", target)
    assert code == (cli.INTERRUPTED if interrupted else cli.INCOMPLETE)
    assert doc["partial"] and doc["interrupted"] == interrupted and doc["logical_bytes"] is None
    assert doc["errors"] == doc["warnings"] == doc["inaccessible_folders"] == 1
    assert "private" not in json.dumps(doc) and load_saved(target).partial


@pytest.mark.parametrize("missing_input", [True, False])
def test_failed_initial_scan_or_export_has_no_success_record(tmp_path, capsys, missing_input):
    private = tmp_path / "private"
    root = private if missing_input else tmp_path
    assert cli.main(["scan", str(root), "--json", str(private / "private.json"), "--ci-summary"]) == 3
    captured = capsys.readouterr()
    assert not captured.out
    assert json.loads(captured.err) == {"kind": "error", "reason": "scan_failed"}
    assert not private.exists()


@pytest.mark.parametrize("live", [False, True])
def test_one_aggregate_record_works_without_previews_or_unfiltered_paths(builds, monkeypatch, capsys, live):
    old, new, root = builds
    args = ("scan", root, "--compare", old) if live else ("compare", old, new)
    monkeypatch.setattr(cli, "_summary", lambda *_: pytest.fail("computed the detailed scan ledger"))
    monkeypatch.setattr(cli, "collect_changes", lambda *_a, **_k: pytest.fail("ranked an unused preview"))
    code, doc = _summary(capsys, *args, "--max-growth", 0, "--growth-budget", "dist=1KiB",
                         "--growth-budget", "unavailable=10", "--breakdown", "--path-contains", "dist")
    assert code == cli.OVER_BUDGET
    assert doc == {"format": "file-tree-cli/1", "kind": "comparison_summary", "before_bytes": 8193,
                   "after_bytes": 5124, "net_change": -3069, "partial": False, "max_depth": None,
                   "breakdown": True, "count": 1,
                   "growth_budget": {"checked": 3, "exceeded": 1, "unknown": 1, "max_over_by": 3072}}


@pytest.mark.parametrize(("rules", "code", "maximum", "unknown"), [
    ((), cli.OK, None, 0),
    (("--growth-budget", "dist=4KiB"), cli.OK, 0, 0),
    (("--growth-budget", "missing=0"), cli.INCOMPLETE, None, 1),
    (("--growth-budget", "dist=0"), cli.OVER_BUDGET, 4096, 0),
])
def test_summary_distinguishes_no_limit_known_zero_and_no_measurement(builds, capsys, rules, code, maximum, unknown):
    old, new, _root = builds
    status, doc = _summary(capsys, "compare", old, new, "--path-contains", "not-visible", "--max-depth", 1, *rules)
    assert status == code and doc["count"] == 0 and doc["max_depth"] == 1 and not doc["partial"]
    assert doc["growth_budget"] == {"checked": int(bool(rules)), "unknown": unknown,
                                    "exceeded": int(code == cli.OVER_BUDGET), "max_over_by": maximum}


@pytest.mark.parametrize("live", [False, True])
def test_explicit_exports_keep_limits_and_their_own_details(builds, capsys, tmp_path, live):
    old, new, root = builds
    plain, shared, csv = (tmp_path / name for name in ("local.html", "share.html", "all.csv"))
    args = (("scan", root, "--compare", old, "--changes-html", plain, "--shared-changes-html", shared)
            if live else ("compare", old, new, "--html", plain, "--shared-html", shared))
    code, doc = _summary(capsys, *args, "--csv", csv, "--limit", 1, "--growth-budget", "dist=0")
    assert code == cli.OVER_BUDGET and doc["count"] > 1
    assert len(csv.read_text("utf-8-sig").splitlines()) == doc["count"] + 1
    assert ">dist</bdi>" in plain.read_text("utf-8") and ">dist</bdi>" not in shared.read_text("utf-8")
    for report in (plain, shared):
        assert report.read_text("utf-8").count('<th scope="row">') == 2
    assert all(key not in doc for key in ("changes", "listed", "saved", "current", "before_root", "after_root"))


def test_unknown_scan_totals_do_not_look_like_zero_and_errors_do_not_print_paths(builds, monkeypatch, capsys):
    old, _new, root = builds
    result = scan(root)
    result.root.error = "private reason"
    result.errors.append((str(root), "private reason"))
    monkeypatch.setattr(cli, "_run_scan", lambda *_: (result, False))
    code, doc = _summary(capsys, "scan", root, "--compare", old, "--max-growth", 0)
    assert code == cli.INCOMPLETE and doc["partial"] and doc["before_bytes"] == 8193
    assert doc["after_bytes"] is doc["net_change"] is None
    assert doc["growth_budget"] == {"checked": 1, "exceeded": 0, "unknown": 1, "max_over_by": None}
    assert "private" not in json.dumps(doc)


@pytest.mark.parametrize(("args", "code"), [
    (("compare", "private-root.json"), 2),
    (("scan", "private-root", "--max-growth", "1GiB"), 2),
    (("compare", "private-root.json", "other.json", "--kind", "private-label"), 2),
    (("compare", "private-root.json", "other.json", "--growth-budget", "private/../value=0"), 2),
    (("compare", "private-root.json", "other.json", "--csv", "private-root.json"), 2),
    (("compare", "private-root.json", "other.json"), 3),
])
def test_errors_never_echo_the_operands(tmp_path, monkeypatch, capsys, args, code):
    monkeypatch.chdir(tmp_path)
    assert cli.main([*args, "--ci-summary"]) == code
    captured = capsys.readouterr()
    assert not captured.out
    assert json.loads(captured.err) == {"kind": "error",
                                        "reason": "invalid_arguments" if code == 2 else "comparison_failed"}
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("flag", ["--ci-summary", "--ci", "--ci-sum"])
def test_invalid_summary_value_does_not_echo_private_arguments(capsys, flag):
    assert cli.main(["compare", "old.json", "today.json", flag + "=private"]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert json.loads(captured.err) == {"kind": "error", "reason": "invalid_arguments"}


def test_standalone_example_has_no_gui_imports_or_path_text_on_either_stream():
    sample = Path(__file__).resolve().parents[1] / "Description/Promo/FileTree-Build-Check"
    source = ("from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
              "assert not any(m.startswith('PySide6') for m in sys.modules); sys.exit(code)")
    command = [sys.executable, "-c", source, "compare", str(sample / "old.json"), str(sample / "today.json"),
               "--max-growth", "1GiB", "--growth-budget", "Artifacts=200MiB", "--breakdown", "--ci-summary"]
    run = subprocess.run(command, capture_output=True, check=False)  # noqa: S603
    assert run.returncode == cli.OVER_BUDGET and not run.stderr and b"Artifacts" not in run.stdout
    assert b"Dev" not in run.stdout and b"2026-" not in run.stdout
    doc = json.loads(run.stdout)
    assert doc["count"] == 1 and doc["net_change"] == 27 * 1024**3
    assert doc["growth_budget"]["exceeded"] == 2
