"""Store-level matching precedes tool-level limits, ranking and export."""

import json
from pathlib import Path
import threading

import pytest

from test_dev_tools import _folder, home as home  # noqa: PLC0414 - shared recorded tree
from test_inventory_csv import _read, codebase as codebase  # noqa: PLC0414 - shared filesystem
from je_file_tree import cli
from je_file_tree.core import pacing
from je_file_tree.core.dev_tools import TOOLS, ToolQuery, ToolUse, dev_tools
from je_file_tree.core.node import PACE_EVERY, Node


def test_grouping_keeps_outer_store_and_recounts_size_allocation_and_coverage(home):
    first = _folder(home, ".cargo/registry", 70, allocated=400)
    second = _folder(home, ".cargo/git", 30, allocated=40)
    _folder(second, "partial", error="private")
    found = dev_tools(home)
    cargo = next(use for use in found if use.tool.key == "cargo")
    assert cargo.incomplete and cargo.incomplete_nodes == {second}
    only, = ToolQuery(path=".CARGO/REg", min_size=70, min_store_size=70).select(found)
    assert only.nodes == [first] and not only.incomplete and only.allocated == 400 and only.size == 70
    incomplete, = ToolQuery(path="cargo/GIT").select(found)
    assert incomplete.nodes == [second] and incomplete.incomplete_nodes == {second} and incomplete.size == 30
    assert ToolQuery(path=".cargo/re", min_size=71).select(found) == []
    assert ToolQuery(tools=("cargo",), min_store_size=31, min_size=80).select(found) == []
    assert not ToolQuery(path=".gradle/caches/.cache/pip").select(found)
    assert ToolQuery().select(found) == found and cargo.nodes == [first, second]
    assert cargo.size == 100 and cargo.allocated == 440 and cargo.incomplete_nodes == {second}


def test_filtered_rank_preserves_global_tool_order_and_largest_store(home):
    pip = _folder(home, "Team A/.cache/pip", 15, allocated=20)
    cargo = _folder(home, "Team A/.cargo/git", 5, allocated=30)
    empty = _folder(home, "Team A/.cargo/registry", 0)
    result = ToolQuery(path="team a/", tools=("pip", "cargo")).select(dev_tools(home))
    assert [group.nodes for group in result] == [[cargo, empty], [pip]]
    assert [group.allocated for group in result] == [30, 20]
    assert ToolQuery(min_store_size=1).select(result)[0].nodes == [cargo]


@pytest.mark.parametrize("kwargs", ({"min_size": -1}, {"min_store_size": -1}, {"min_store_size": 1.1}))
def test_invalid_floors(kwargs):
    with pytest.raises(ValueError, match="nonnegative"):
        ToolQuery(**kwargs)


def test_large_store_list_can_be_cancelled_between_batches(monkeypatch):
    cancel = threading.Event()
    group = ToolUse(TOOLS[0], [Node(str(i), True, size=1) for i in range(PACE_EVERY + 1)],
                    size=PACE_EVERY + 1)
    monkeypatch.setattr(pacing, "give_way", cancel.set)
    assert ToolQuery(min_store_size=1).select([group], cancel=cancel) is None
    assert cancel.is_set() and len(group.nodes) == PACE_EVERY + 1
    assert ToolQuery().select([], cancel=cancel) is None


def test_command_summary_csv_and_preview_count_only_matching_stores(codebase, tmp_path, capsys):
    target = tmp_path / "private.csv"
    args = ["dev-tools", str(codebase), "--path-contains", ".carGO/", "--min-store-size", "2",
            "--min-size", "3", "--store-limit", "1", "--csv", str(target)]
    assert cli.main(args) == cli.OK
    _, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert report["detected"] == 2 and report["count"] == report["listed"] == 1
    group, = report["entries"]
    assert group["tool"] == "cargo" and group["bytes"] == 3 and group["store_count"] == 1
    row, = _read(target)
    assert Path(row["path"]) == codebase / ".cargo/git" and float(row["share_of_tool"]) == 1.0
    first = target.read_bytes()
    assert cli.main([*args, "--ci-summary"]) == cli.OK
    result = capsys.readouterr()
    short = json.loads(result.out)
    assert not result.err and short["totals"] == report["totals"] and target.read_bytes() == first
    assert "cargo" not in result.out.casefold() and "private" not in result.out
    args[args.index("--min-size") + 1] = "4"
    assert cli.main([*args, "--ci-summary"]) == cli.OK
    assert json.loads(capsys.readouterr().out)["count"] == 0 and _read(target) == []


def test_filter_keeps_global_incomplete_status_when_matching_store_is_complete(codebase, capsys):
    args = ["dev-tools", str(codebase), "--exclude", "unknown", "--path-contains", "cargo", "--ci-summary"]
    assert cli.main(args) == cli.INCOMPLETE
    record = json.loads(capsys.readouterr().out)
    assert record["partial"] and record["totals"]["complete"] and record["totals"]["bytes"] == 4
    assert record["totals"]["store_count"] == 2 and record["count"] == 1
