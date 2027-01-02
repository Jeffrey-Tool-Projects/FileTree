"""Aggregate tool usage stays equivalent to filtering the full inventory without retaining locations."""

import json
import threading

import pytest

from test_dev_tools import _folder, home as home  # noqa: PLC0414 - shared recorded tree
from test_inventory_csv import codebase as codebase  # noqa: PLC0414 - shared workspace
from je_file_tree import cli, cli_reports
from je_file_tree.core import dev_tools as tools
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.dev_tools import ToolQuery, ToolSummary, dev_tools, summarise_tools
from je_file_tree.core.inventory_page import InventoryPage, prepare_inventory
from je_file_tree.core.node import PACE_EVERY, Node
from je_file_tree.core.projects import ProjectInventory
from je_file_tree.core.report import ReportCancelledError
from je_file_tree.core.scanner import scan


@pytest.mark.parametrize("query", [
    ToolQuery(), ToolQuery(tools=("cargo",)), ToolQuery(tools=("pip", "npm"), min_size=1200),
    ToolQuery(path="Team α"), ToolQuery(path="TEAM Α/.CaRgO"), ToolQuery(path="CaChE/pip"),
    ToolQuery(min_store_size=80), ToolQuery(min_store_size=50, min_size=100),
    ToolQuery(path="never matches"), ToolQuery(min_size=2**61),
])
@pytest.mark.parametrize("shared", [False, True])
def test_totals_match_full_inventory_for_all_filters_and_gaps(home, shared, query):
    _folder(home, "Team α/.cargo/git", 50, allocated=200)
    _folder(home, "Team α/.cargo/registry", 50, allocated=40)
    _folder(home, "Team α/.cargo/git/unknown", error="denied")
    _folder(home, "Team β/.cache/pip", 2**61 + 17, allocated=120)
    _folder(home, "Team α/.npm", 0)
    _folder(home, "Team α/.npm/.cache/pip", 800)
    _folder(home, "Team α/.ollama/models", 4000, is_link=True)
    _folder(home, "AppData/Local/uv/cache", 0)
    coverage = coverage_of(home) if shared else None
    uses = dev_tools(home, coverage=coverage)
    expected = ToolSummary.from_uses(query.select(uses), detected=len(uses))
    totals = summarise_tools(home, query=query, coverage=coverage)
    assert totals == expected and totals.detected == 5


def test_equal_size_store_order_keeps_previous_sibling_priority_even_across_roots():
    virtual = Node("", True, children=[])
    expected = []
    for drive in ("C:\\", "D:\\"):
        root = Node(drive, True, children=[], parent=virtual)
        virtual.children.append(root)
        for i in range(4):
            expected.append(_folder(root, "work" * (i + 1) + "/.npm", 7))
    use, = dev_tools(virtual)
    assert use.nodes == expected[::-1]
    assert summarise_tools(virtual) == ToolSummary.from_uses([use])


def test_wide_summary_streams_before_the_next_batch_and_avoids_detailed_paths(monkeypatch):
    root = Node("work", True, children=[])
    for i in range(PACE_EVERY * 4):
        project = Node(str(i), True, children=[], parent=root)
        root.children.append(project)
        _folder(project, ".npm", 1)
    coverage = coverage_of(root)
    original_path = Node.path
    inspected = 0

    class Streaming(list):
        def __iter__(self):
            nonlocal inspected
            for node in super().__iter__():
                inspected += 1
                yield node

    def recorded_path(node):
        assert node is root
        return original_path.__get__(node)

    def no_details(*_args, **_kwargs):
        pytest.fail("summary must not retain or sort matching nodes")

    matches = tools._matches

    def during_stream(*args):
        if not observed:
            observed.append(inspected)
        return matches(*args)

    observed = []
    root.children = Streaming(root.children)
    monkeypatch.setattr(Node, "path", property(recorded_path))
    monkeypatch.setattr(tools, "_count", no_details)
    monkeypatch.setattr(tools, "_matches", during_stream)
    usage = summarise_tools(root, coverage=coverage)
    assert observed == [1] and inspected == len(root.children)
    assert usage.rows[0].stores == usage.rows[0].size == len(root.children)


def test_cancel_mid_walk_or_during_nested_coverage_discards_all_totals(home, monkeypatch):
    cancel = threading.Event()
    coverage = coverage_of(home)

    def stop(*_args, **_kwargs):
        cancel.set()

    monkeypatch.setattr(tools, "coverage_of", stop)
    assert summarise_tools(home, cancel=cancel) is None and cancel.is_set()
    assert summarise_tools(home, cancel=cancel, coverage=coverage) is None
    cancel.clear()
    monkeypatch.setattr(tools, "give_way", stop)
    assert summarise_tools(home, cancel=cancel, coverage=coverage) is None and cancel.is_set()
    with pytest.raises(ReportCancelledError):
        prepare_inventory(home, coverage=coverage, cancel=cancel)


def test_page_and_ci_need_no_store_lists_and_equal_the_detailed_exports(codebase, tmp_path, capsys, monkeypatch):
    root = scan(codebase).root
    coverage = coverage_of(root)
    projects = ProjectInventory(root, coverage=coverage, review_limit=0).collect(limit=1)
    expected = InventoryPage.from_results(projects, dev_tools(root, coverage=coverage), coverage)
    full, compact = tmp_path / "full.html", tmp_path / "compact.html"
    args = ["scan", str(codebase), "--ci-summary", "--inventories", "--inventory-html"]
    assert cli.main([*args, str(full), "--dev-tools-csv", str(tmp_path / "all.csv")]) == cli.OK
    original = json.loads(capsys.readouterr().out)
    monkeypatch.setattr(tools, "_count", lambda *_a, **_kw: pytest.fail("unnecessary store collection"))
    assert prepare_inventory(root, coverage=coverage) == expected
    assert cli.main([*args, str(compact)]) == cli.OK
    assert json.loads(capsys.readouterr().out) == original
    assert compact.read_bytes() == full.read_bytes()
    assert cli.main(["dev-tools", str(codebase), "--ci-summary", "--tool", "cargo"]) == cli.OK
    summary = json.loads(capsys.readouterr().out)
    assert summary["count"] == 1 and summary["detected"] == 2


@pytest.mark.parametrize("command", ["scan", "dev-tools"])
def test_stopped_compact_ci_publishes_no_partial_totals(codebase, monkeypatch, capsys, tmp_path, command):
    path = tmp_path / "page.html"
    path.write_bytes(b"original")

    def stop(*_args, cancel, **_kwargs):
        cancel.set()

    monkeypatch.setattr(cli if command == "scan" else cli_reports, "summarise_tools", stop)
    options = ["--inventories", "--inventory-html", str(path)] if command == "scan" else []
    assert cli.main([command, str(codebase), "--ci-summary", *options]) == cli.INTERRUPTED
    out, err = capsys.readouterr()
    assert not err and path.read_bytes() == b"original"
    if command == "scan":
        assert not out
    else:
        status = json.loads(out)
        assert status["partial"] and status["interrupted"]
        assert all(status[key] is None for key in ("detected", "count", "totals"))
