"""A build can collect both inventories, growth limits and private exports from one scan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_inventory_csv import _read, codebase as codebase  # noqa: PLC0414 - shared workspace
from je_file_tree import cli, cli_reports
from je_file_tree.core.projects import ProjectInventory
from je_file_tree.core.scanner import scan


def _run(capsys, *args, code=cli.OK):
    assert cli.main([*map(str, args), "--ci-summary"]) == code
    result = capsys.readouterr()
    assert not result.err and len(result.out.splitlines()) == 1
    document = json.loads(result.out)
    assert document["format"] == "file-tree-cli/1"
    return document


def _count_calls(monkeypatch, module, attr, calls):
    original = getattr(module, attr)

    def count(*args, **kwargs):
        calls.append(attr)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, attr, count)


@pytest.mark.parametrize("exports", [False, True])
@pytest.mark.parametrize("exclude", [False, True])
def test_one_scan_per_build_and_one_traversal_per_inventory_even_with_csv(
        capsys, monkeypatch, codebase, tmp_path, exports, exclude):
    common = [codebase, "--limit", 1]
    status = cli.OK
    if exclude:
        common += ["--exclude", "unknown"]
        status = cli.INCOMPLETE
    baseline = _run(capsys, "scan", *common, code=status)
    projects = _run(capsys, "projects", *common, code=status)
    tools = _run(capsys, "dev-tools", *common, code=status)
    counts = []
    for module, name in ((cli, "scan"), (ProjectInventory, "collect"), (cli, "dev_tools"), (cli, "summarise_tools")):
        _count_calls(monkeypatch, module, name, counts)
    for method in ("_project", "_tool_row"):
        monkeypatch.setattr(cli_reports, method, lambda *_a, **_k: pytest.fail("unexpected preview"))
    project = tmp_path / "private-projects.csv"
    locations = tmp_path / "private-raw.csv"
    stores = tmp_path / "private-tools.csv"
    args = ["--projects-csv", project, "--project-locations-csv", locations, "--dev-tools-csv", stores]
    short = _run(capsys, "scan", *common, "--inventories", *(args if exports else []), code=status)
    assert counts == ["scan", "collect", "dev_tools" if exports else "summarise_tools"]
    inventory = short.pop("inventories")
    assert short == baseline and inventory["partial"] is exclude
    assert set(inventory) == {"projects", "dev_tools", "partial"}
    for name, document in (("projects", projects), ("dev_tools", tools)):
        assert inventory[name] == {key: document[key] for key in ("detected", "count", "totals")}
        assert all(isinstance(value, (bool, int, float)) for value in inventory[name]["totals"].values())
    assert inventory["projects"]["totals"]["complete"] is True
    assert inventory["dev_tools"]["totals"]["complete"] is not exclude
    assert not any(name in json.dumps(inventory, ensure_ascii=False)
                   for name in ("private", "工程", "Cargo", "root", "mobile", "pip", "unknown"))
    if exports:
        assert len(_read(project)) == inventory["projects"]["count"] == 3
        assert len(_read(locations)) == inventory["projects"]["totals"]["location_count"] == 1
        assert len(_read(stores)) == inventory["dev_tools"]["totals"]["store_count"] == 3
        assert all(str(codebase) in row["path"] for row in _read(stores))
    else:
        assert list(tmp_path.iterdir()) == [codebase]


def test_comparison_filters_and_limits_do_not_hide_current_inventory(capsys, codebase, tmp_path):
    before = tmp_path / "private-before.json"
    start = _run(capsys, "scan", codebase, "--inventories", "--json", before)
    snapshot = before.read_bytes()
    (codebase / "root/inner/private.go").write_bytes(b"abcde")
    (codebase / ".cache/pip/wheel").write_bytes(b"1234567")
    args = ("scan", codebase, "--compare", before, "--max-growth", 1, "--path-contains", "private-unmatched")
    result = _run(capsys, *args, "--inventories", code=cli.OVER_BUDGET)
    current = result.pop("inventories")
    assert result == _run(capsys, *args, code=cli.OVER_BUDGET)
    assert result["count"] == 0 and result["net_change"] == 9 and result["growth_budget"]["max_over_by"] == 8
    assert current["projects"]["totals"]["bytes"] == start["inventories"]["projects"]["totals"]["bytes"] + 5
    assert current["dev_tools"]["totals"]["bytes"] == start["inventories"]["dev_tools"]["totals"]["bytes"] + 4
    assert current == _run(capsys, "scan", codebase, "--inventories")["inventories"]
    assert before.read_bytes() == snapshot and "private" not in json.dumps(result)


def test_older_partial_baseline_does_not_mark_current_inventories_partial(tmp_path, capsys, codebase):
    path = tmp_path / "old.json"
    _run(capsys, "scan", codebase, "--exclude", "unknown", "--json", path, code=cli.INCOMPLETE)
    measured = _run(capsys, "scan", codebase, "--compare", path, "--inventories", code=cli.INCOMPLETE)
    assert measured["partial"] and measured["net_change"] is None
    assert not measured["inventories"]["partial"]
    assert measured["inventories"]["dev_tools"]["totals"]["complete"]


def test_empty_combined_and_overlapping_categories_are_distinct(tmp_path, capsys):
    left, right = tmp_path / "private-left", tmp_path / "private-right"
    left.mkdir()
    right.mkdir()
    args = ("scan", left, "--also", right, "--inventories")
    empty = _run(capsys, *args)
    assert empty["logical_bytes"] == 0
    for name in ("projects", "dev_tools"):
        assert empty["inventories"][name]["count"] == empty["inventories"][name]["totals"]["bytes"] == 0
    (right / "go.mod").write_bytes(b"a")
    (right / ".cache/pip").mkdir(parents=True)
    (right / ".cache/pip/entry").write_bytes(b"xyz")
    measured = _run(capsys, *args)
    assert measured["logical_bytes"] == measured["inventories"]["projects"]["totals"]["bytes"] == 4
    assert measured["inventories"]["dev_tools"]["totals"]["bytes"] == 3
    assert "private" not in json.dumps(measured)


@pytest.mark.parametrize("live", [False, True])
def test_stopped_scan_never_implies_empty_inventories(capsys, monkeypatch, codebase, tmp_path, live):
    path = tmp_path / "old.json"
    _run(capsys, "scan", codebase, "--json", path)
    result = scan(codebase)
    result.warnings.append("private warning")

    def stop(_args, cancel):
        cancel.set()
        return result, True

    monkeypatch.setattr(cli, "_run_scan", stop)
    monkeypatch.setattr(ProjectInventory, "collect", lambda *a, **k: pytest.fail("unnecessary traversal"))
    monkeypatch.setattr(cli, "dev_tools", lambda *a, **k: pytest.fail("unnecessary traversal"))
    monkeypatch.setattr(cli, "summarise_tools", lambda *a, **k: pytest.fail("unnecessary summary"))
    options = ["--compare", path] if live else []
    summary = _run(capsys, "scan", codebase, "--inventories", *options, code=cli.INTERRUPTED)
    assert summary["partial"] and summary["inventories"] is None
    assert "private" not in json.dumps(summary)


@pytest.mark.parametrize("during", ["projects", "tools", "write"])
def test_aborting_during_inventory_or_export_does_not_publish_partial_counts(
        during, tmp_path, capsys, monkeypatch, codebase):
    path = tmp_path / "private-stores.csv"
    path.write_bytes(b"original")

    def stop(*_args, cancel, **_kwargs):
        cancel.set()

    if during == "projects":
        monkeypatch.setattr(ProjectInventory, "collect", stop)
    else:
        monkeypatch.setattr(cli, "dev_tools" if during == "tools" else "write_stores", stop)
    assert cli.main(["scan", str(codebase), "--inventories", "--ci-summary", "--dev-tools-csv",
                     str(path)]) == cli.INTERRUPTED
    assert capsys.readouterr() == ("", "") and path.read_bytes() == b"original"


@pytest.mark.parametrize("flag", ["--projects-csv", "--project-locations-csv", "--dev-tools-csv"])
def test_export_failure_is_a_single_redacted_error(flag, codebase, tmp_path, capsys):
    path = tmp_path / "private-subdir" / "result.csv"
    assert cli.main(["scan", str(codebase), "--ci-summary", "--inventories", flag, str(path)]) == cli.IO_ERROR
    streams = capsys.readouterr()
    assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "scan_failed"}


def test_inventories_require_a_live_summary_and_default_scan_does_no_extra_work(monkeypatch, capsys, codebase):
    monkeypatch.setattr(ProjectInventory, "collect", lambda *a, **k: pytest.fail("unused projects"))
    monkeypatch.setattr(cli, "dev_tools", lambda *a, **k: pytest.fail("unused tools"))
    monkeypatch.setattr(cli, "summarise_tools", lambda *a, **k: pytest.fail("unused summary"))
    assert "inventories" not in _run(capsys, "scan", codebase)
    assert cli.main(["scan", str(codebase), "--inventories"]) == cli.INVALID_ARGUMENTS
    assert "--ci-summary" in capsys.readouterr().err
    for command in (["projects", "private"], ["dev-tools", "private"], ["compare", "private", "private"]):
        assert cli.main([*command, "--ci-summary", "--inventories"]) == cli.INVALID_ARGUMENTS
        streams = capsys.readouterr()
        assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "invalid_arguments"}


def test_documented_single_scan_commands_run_in_every_language(codebase, capsys):
    guides = sorted((Path(__file__).resolve().parents[1] / "docs").glob("guide*.md"))
    assert len(guides) == 5
    for guide in guides:
        args, = (line.split()[1:] for line in guide.read_text(encoding="utf-8").splitlines()
                 if line.startswith("je-file-tree-cli scan ") and "--inventories" in line)
        args[args.index(r"D:\Dev")] = str(codebase)
        assert cli.main(args) == cli.OK
        output = capsys.readouterr()
        assert not output.err and len(output.out.splitlines()) == 1
        counts = json.loads(output.out)["inventories"]
        assert counts["projects"]["count"] == counts["dev_tools"]["totals"]["store_count"] == 3
