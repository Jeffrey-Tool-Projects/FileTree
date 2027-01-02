"""Project and tool-store CSV reports cover the full query and publish only complete files."""

import csv
import json
import os
import threading
from pathlib import Path

import pytest

from conftest import make_tree
from test_cleanup import age_tree
from je_file_tree import cli
from je_file_tree.core import export, inventory_csv
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.dev_tools import dev_tools
from je_file_tree.core.node import Node
from je_file_tree.core.projects import ProjectInventory, ProjectQuery
from je_file_tree.core.scanner import scan


@pytest.fixture
def codebase(tmp_path):
    root = tmp_path / "資料,工程"
    root.mkdir()
    make_tree(root, {"root": {"go.work": b"x", "inner": {"go.mod": b"abc", "main.go": b"12"}},
                     "mobile": {"Package.swift": b"x", ".build": {"binary": b"123456"}},
                     ".cache": {"pip": {"unknown": {"a": b"z"}, "wheel": b"xyz"}},
                     ".cargo": {"registry": {"a": b"1"}, "git": {"b": b"234"}}})
    return root


def _read(path):
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_one_scan_writes_both_full_inventories_with_coverage(codebase, tmp_path, capsys, monkeypatch):
    calls, real = [], cli.scan
    monkeypatch.setattr(cli, "scan", lambda *a, **k: calls.append(True) or real(*a, **k))
    projects, tools, details = tmp_path / "projects-%d.csv", tmp_path / "stores.csv", tmp_path / "paths.csv"
    code = cli.main(["scan", str(codebase), "--limit", "1", "--exclude", "unknown",
                     "--projects-csv", str(projects), "--dev-tools-csv", str(tools),
                     "--project-locations-csv", str(details)])
    assert code == cli.INCOMPLETE and len(calls) == 1 and json.loads(capsys.readouterr().out)["partial"]
    rows = _read(next(tmp_path.glob("projects-????????.csv")))
    assert len(rows) == 3 and set(rows[0]) == set(inventory_csv.PROJECT_COLUMNS)
    assert all(row["complete"] == "1" and row["scan_complete"] == "0" for row in rows)
    assert sum(int(row["size_bytes"]) for row in rows if row["included_in_totals"] == "1") == 13
    assert next(row for row in rows if Path(row["path"]).name == "inner")["included_in_totals"] == "0"
    mobile = next(row for row in rows if Path(row["path"]).name == "mobile")
    assert mobile["location_count"] == "1" and mobile["reviewable_bytes"] == "0"
    path, = _read(details)
    assert path["project_path"] == path["owner_path"] == str(codebase / "mobile")
    assert path["path"] == str(codebase / "mobile/.build") and path["size_bytes"] == "6"
    assert path["complete"] == "1" and path["scan_complete"] == "0"
    stores = _read(tools)
    assert len(stores) == 3 and set(stores[0]) == set(inventory_csv.STORE_COLUMNS)
    assert all(row["scan_complete"] == "0" for row in stores)
    assert [(row["tool"], row["complete"]) for row in stores if row["tool"] == "pip"] == [("pip", "0")]
    assert sum(float(row["share_of_tool"]) for row in stores if row["tool"] == "cargo") == 1


def test_all_matches_ignore_preview_limits_but_respect_kind_tool_and_path_filters(codebase, tmp_path, capsys):
    target = tmp_path / "all.csv"
    assert cli.main(["projects", str(codebase), "--kind", "go", "--csv", str(target), "--limit", "1"]) == cli.OK
    _, document = map(json.loads, capsys.readouterr().out.splitlines())
    assert document["count"] == 2 and document["listed"] == 1 and len(_read(target)) == 2
    assert document["entries"][0]["included_in_totals"] and document["totals"]["bytes"] == 6
    assert cli.main(["projects", str(codebase), "--path-contains", "inner", "--csv", str(target)]) == cli.OK
    selected, = _read(target)
    assert selected["path"] == str(codebase / "root/inner") and selected["included_in_totals"] == "1"
    capsys.readouterr()
    assert cli.main(["dev-tools", str(codebase), "--tool", "cargo", "--store-limit", "1",
                     "--limit", "1", "--csv", str(target)]) == cli.OK
    _, document = map(json.loads, capsys.readouterr().out.splitlines())
    assert document["entries"][0]["listed"] == 1
    assert {row["path"] for row in _read(target)} == {str(codebase / ".cargo/git"), str(codebase / ".cargo/registry")}


@pytest.mark.parametrize("command", ["projects", "dev-tools"])
def test_cancel_during_export_preserves_previous_file_and_removes_temporary(codebase, tmp_path, monkeypatch, command):
    cancel = threading.Event()
    root = scan(codebase).root
    target = tmp_path / "report.csv"
    target.write_bytes(b"previous")
    original = export.spreadsheet_text

    def stop_at_first_path(value):
        if str(codebase) in value:
            cancel.set()
        return original(value)

    monkeypatch.setattr(export, "spreadsheet_text", stop_at_first_path)
    if command == "projects":
        result = ProjectInventory(root).collect(csv=target, cancel=cancel)
    else:
        result = inventory_csv.write_stores(dev_tools(root), target, scan_complete=True, cancel=cancel)
    assert result is None and cancel.is_set() and target.read_bytes() == b"previous"
    assert not tuple(tmp_path.glob(".file-tree-*.tmp"))


def test_formula_like_path_stays_text_and_partial_scans_do_not_suggest_review(tmp_path):
    root = Node("=name", True, children=[])
    root.children.append(Node("go.mod", False, parent=root))
    target = tmp_path / "table.csv"
    report = ProjectInventory(root, partial=True).collect(csv=target)
    row, = _read(target)
    assert report.incomplete and row["path"] == "'=name" and row["reviewable_count"] == "0"
    assert row["complete"] == row["scan_complete"] == "0"


@pytest.mark.parametrize("flag", ["--projects-csv", "--dev-tools-csv", "--project-locations-csv"])
def test_inventory_names_cannot_alias_other_reports_or_a_comparison(codebase, tmp_path, flag, monkeypatch):
    before = tmp_path / "source.json"
    export.export_json(scan(codebase).root, before)
    original = before.read_bytes()
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("refuse before scanning"))
    for other in ("--compare", "--largest", "--json", "--folders"):
        args = ["scan", str(codebase), flag, str(before), other, str(before)]
        assert cli.main(args) == cli.INVALID_ARGUMENTS
    assert before.read_bytes() == original


@pytest.mark.parametrize("flag", ["--csv", "--locations-csv"])
def test_policy_and_its_alias_cannot_be_overwritten_by_csv(codebase, tmp_path, monkeypatch, flag):
    policy = tmp_path / "policy.json"
    original = CleanupPolicy().dumps().encode("utf-8")
    policy.write_bytes(original)
    alias = tmp_path / "alias.csv"
    os.link(policy, alias)
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("refuse before scanning"))
    for target in (policy, alias):
        assert cli.main(["projects", str(codebase), flag, str(target), "--policy", str(policy)]) == 2
        assert target.read_bytes() == original


def test_locations_csv_is_disjoint_and_exceeds_both_display_limits(tmp_path, capsys, monkeypatch):
    root = tmp_path / "work"
    root.mkdir()
    make_tree(root, {"app": {"go.work": b"go", ".git": b"gitdir",
                            "engine": {"Cargo.toml": b"rust", "target": {"lib": b"binary"}}},
                     "web": {"package.json": b"{}", "node_modules": {"lib": b"pkg"}}})
    age_tree(root)
    summaries, details = tmp_path / "rows.csv", tmp_path / "paths.csv"
    calls, collect = [], ProjectInventory.collect
    monkeypatch.setattr(ProjectInventory, "collect", lambda *args, **kw: calls.append(True) or collect(*args, **kw))
    flags = ["projects", str(root), "--limit", "1", "--locations", "1",
             "--csv", str(summaries), "--locations-csv", str(details)]
    assert cli.main(flags) == cli.OK and len(calls) == 1
    _, document = map(json.loads, capsys.readouterr().out.splitlines())
    project, = document["entries"]
    assert project["location_count"] == 2 and len(project["locations"]) == 1
    paths = {row["path"]: row for row in _read(details)}
    assert len(_read(summaries)) == len(paths) == len(_read(details)) == document["totals"]["location_count"] == 3
    assert sum(int(item["size_bytes"]) for item in paths.values()) == 15
    pointer, nested = paths[str(root / "app/.git")], paths[str(root / "app/engine/target")]
    assert set(nested) == set(inventory_csv.LOCATION_COLUMNS)
    assert pointer["kind"] == "git_pointer" and pointer["reviewable"] == "0"
    assert nested["project_path"] == str(root / "app") and nested["owner_path"] == str(root / "app/engine")
    assert nested["reviewable"] == "1" and float(nested["share_of_project"]) == 6 / 18
    assert cli.main([*flags, "--kind", "rust"]) == cli.OK
    selected, = _read(details)
    assert selected["project_path"] == selected["owner_path"] == nested["owner_path"]
    assert float(selected["share_of_project"]) == 6 / 10
    assert cli.main([*flags, "--kind", "go"]) == cli.OK
    assert len(_read(details)) == 2 and len(_read(summaries)) == 1


def test_location_and_project_output_cannot_be_the_same_file(tmp_path, codebase, monkeypatch):
    target = tmp_path / "previous.csv"
    target.write_bytes(b"preserved")
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("reject before scanning"))
    assert cli.main(["projects", str(codebase), "--locations-csv", str(target), "--csv", str(target)]) == 2
    assert cli.main(["scan", str(codebase), "--project-locations-csv", str(target), "--projects-csv", str(target)]) == 2
    with pytest.raises(ValueError, match="different"):
        ProjectInventory(scan(codebase).root).collect(csv=target, locations_csv=target)
    assert target.read_bytes() == b"preserved"


def test_interrupted_location_write_discards_both_staged_csv_files(tmp_path, codebase, monkeypatch):
    rows, paths = tmp_path / "rows.csv", tmp_path / "paths.csv"
    for path in (rows, paths):
        path.write_bytes(b"original")
    cancel = threading.Event()
    original = export.spreadsheet_text

    def stop_at_location(cell):
        if cell == str(codebase / "mobile/.build"):
            cancel.set()
        return original(cell)

    monkeypatch.setattr(export, "spreadsheet_text", stop_at_location)
    source = ProjectInventory(scan(codebase).root)
    assert source.collect(csv=rows, locations_csv=paths, cancel=cancel) is None
    assert cancel.is_set() and rows.read_bytes() == paths.read_bytes() == b"original"
    assert not tuple(tmp_path.glob(".file-tree-*.tmp"))


def test_location_export_escapes_paths_and_never_promotes_a_stopped_scan(tmp_path):
    root = Node("=untrusted", True, children=[], size=25)
    root.children.append(Node(".git", False, parent=root, size=25))
    target = tmp_path / "paths.csv"
    source = ProjectInventory(root, partial=True)
    report = source.collect(query=ProjectQuery(("git",)), locations_csv=target)
    row, = _read(target)
    assert report.totals.location_count == 1
    assert row["project_path"] == row["owner_path"] == "'=untrusted" and row["path"].startswith("'=")
    assert row["kind"] == "git_pointer" and row["reviewable"] == row["complete"] == row["scan_complete"] == "0"
