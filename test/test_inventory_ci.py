"""Aggregate inventories in build logs, including partial scans and separately requested CSVs."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from test_inventory_csv import _read, codebase as codebase  # noqa: PLC0414 - shared fixture
from test_project_review import build_workspace as build_workspace  # noqa: PLC0414 - shared fixture
from je_file_tree import cli, cli_reports
from je_file_tree.core.scanner import scan


def _summary(capsys, *argv, code=cli.OK):
    assert cli.main([*map(str, argv), "--ci-summary"]) == code
    streams = capsys.readouterr()
    assert not streams.err and len(streams.out.splitlines()) == 1
    data = json.loads(streams.out)
    assert data["format"] == "file-tree-cli/1"
    assert data["kind"] == argv[0].replace("-", "_") + "_summary"
    assert all(isinstance(v, (int, float, bool)) or v is None for k, v in data.items()
               if k not in {"kind", "format", "totals"})
    assert all(isinstance(v, (int, float, bool)) for v in (data["totals"] or {}).values())
    assert not {"root", "roots", "entries", "sort", "filters", "listed"} & data.keys()
    return data


@pytest.mark.parametrize("command", ("projects", "dev-tools"))
def test_no_row_payload_or_raw_scan_output_and_csv_still_covers_all_locations(
        codebase, tmp_path, capsys, monkeypatch, command):
    args = [command, str(codebase), "--limit", "1"]
    args += ["--locations", "1"] if command == "projects" else ["--store-limit", "1"]
    assert cli.main(args) == cli.OK
    scan_summary, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert report["listed"] == 1 and report["count"] > 1
    monkeypatch.setattr(cli, "_summary", lambda *_: pytest.fail("built a detailed report"))
    for function in ("_project", "_tool_row"):
        monkeypatch.setattr(cli_reports, function, lambda *_a, **_k: pytest.fail("built an unnecessary path row"))
    target = tmp_path / "private-names.csv"
    data = _summary(capsys, *args, "--csv", target)
    assert not data["interrupted"] and not data["partial"]
    assert data["known_bytes"] == data["logical_bytes"] == scan_summary["logical_bytes"]
    assert data["detected"] == report["detected"] and data["count"] == report["count"]
    assert data["totals"] == report["totals"]
    rows = _read(target)
    assert len(rows) == 3 and all(str(codebase) in row["path"] for row in rows)


def test_project_policy_path_filter_and_location_export_use_all_eligible_bytes(
        build_workspace, tmp_path, capsys):
    root, policy = build_workspace
    policy_path = tmp_path / "private-policy.json"
    policy_path.write_text(policy.dumps(), encoding="utf-8")
    target = tmp_path / "private-output.csv"
    args = ["projects", root, "--path-contains", "outer", "--reviewable-only", "--policy", policy_path,
            "--sort", "reviewable", "--limit", 1]
    summary = _summary(capsys, *args)
    assert summary == _summary(capsys, *args, "--locations-csv", target, "--locations", 1)
    assert summary["reviewable_only"] and (summary["detected"], summary["count"]) == (6, 3)
    totals = summary["totals"]
    assert totals["scopes"] == 1 and totals["reviewable_count"] == totals["location_count"] == 2
    assert totals["reviewable_bytes"] == 320 and totals["git_bytes"] == 10_000
    rows = _read(target)
    assert len(rows) == 2 and all(row["reviewable"] == "1" for row in rows)
    assert {Path(row["owner_path"]).name for row in rows} == {"rust", "web"}


def test_filtered_stores_and_empty_measurements_are_totals_before_limits(codebase, capsys):
    args = ("dev-tools", codebase, "--tool", "cargo", "--store-limit", 1)
    data = _summary(capsys, *args)
    assert data["detected"] == 2 and data["count"] == 1
    assert data["totals"]["bytes"] == 4 and data["totals"]["store_count"] == 2
    none = _summary(capsys, *args, "--min-size", "1GiB")
    assert none["count"] == none["totals"]["bytes"] == 0
    assert none["totals"]["complete"] and not none["partial"]


@pytest.mark.parametrize("command", ("projects", "dev-tools"))
def test_incomplete_scan_distinguishes_a_partial_branch_from_a_complete_match(command, codebase, capsys):
    result = _summary(capsys, command, codebase, "--exclude", "unknown", code=cli.INCOMPLETE)
    assert result["partial"] and not result["interrupted"] and result["known_bytes"] > 0
    assert result["logical_bytes"] is result["files"] is result["folders"] is None
    assert result["skipped_folders"] == 1
    assert result["totals"]["complete"] == (command == "projects")


@pytest.mark.parametrize("command", ("projects", "dev-tools"))
@pytest.mark.parametrize("during_scan", [True, False])
def test_stopped_inventory_cannot_report_an_empty_success(
        command, during_scan, codebase, capsys, monkeypatch, tmp_path):
    captured = scan(codebase)
    captured.warnings.append("private cache name")
    captured.errors.append((str(codebase), "private details"))

    def stop(_args, cancel):
        cancel.set()
        return captured, during_scan

    monkeypatch.setattr(cli, "_run_scan", stop)
    target = tmp_path / "private.csv"
    target.write_bytes(b"keep")
    data = _summary(capsys, command, codebase, "--csv", target, code=cli.INTERRUPTED)
    assert data["partial"] and data["interrupted"]
    assert data["errors"] == data["warnings"] == 1
    assert data["totals"] is data["count"] is data["detected"] is None
    assert target.read_bytes() == b"keep"


@pytest.mark.parametrize(("args", "code"), [
    (("projects", "private", "--kind", "secret"), 2),
    (("projects", ".", "--csv", "secret.csv", "--locations-csv", "secret.csv"), 2),
    (("dev-tools", "private", "--tool", "secret"), 2),
    (("dev-tools", ".", "--store-limit", "private"), 2),
    (("projects", ".", "--policy", "private.json"), 3),
    (("dev-tools", "private"), 3),
    (("projects", ".", "--locations-csv", "private/file.csv"), 3),
    (("dev-tools", ".", "--csv", "private/file.csv"), 3),
])
def test_error_categories_never_echo_input_paths_or_publish_an_early_summary(
        args, code, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main([*args, "--ci-summary"]) == code
    streams = capsys.readouterr()
    assert not streams.out
    assert json.loads(streams.err) == {"kind": "error",
                                      "reason": "invalid_arguments" if code == 2 else "inventory_failed"}
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("command", ("projects", "dev-tools"))
def test_inventory_summary_in_standalone_process_with_no_gui(command, codebase):
    source = ("from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
              "assert not any(m.startswith(('PySide6', 'je_file_tree.gui')) for m in sys.modules); sys.exit(code)")
    cmd = [sys.executable, "-c", source, command, str(codebase), "--ci-summary"]
    run = subprocess.run(cmd, capture_output=True, check=False)  # noqa: S603
    assert run.returncode == cli.OK and not run.stderr and len(run.stdout.splitlines()) == 1
    assert "工程" not in json.dumps(json.loads(run.stdout), ensure_ascii=False)
    assert json.loads(run.stdout)["count"] > 1
