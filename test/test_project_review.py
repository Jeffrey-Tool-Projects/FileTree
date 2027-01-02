"""Review limits, filtering and ranking use the complete eligible subset of recorded builds."""

import csv
import json
import threading
from pathlib import Path

import pytest

from conftest import make_tree
from test_cleanup import age_tree
from je_file_tree import cli
from je_file_tree.core.cleanup import CleanupGroup
from je_file_tree.core.cleanup_catalog import DETAILS
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.node import PACE_EVERY, Node
from je_file_tree.core.projects import ProjectInventory, ProjectQuery
from je_file_tree.core.scanner import scan


@pytest.fixture
def build_workspace(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    make_tree(root, {
        "fresh": {"package.json": b"x", "node_modules": {"unreviewed": b"A" * 8000}},
        "outer": {"go.work": b"x", ".git": {"objects": {"pack": b"B" * 10000}},
                  "rust": {"Cargo.toml": b"x", "target": {"binary": b"R" * 250}},
                  "web": {"package.json": b"x", "node_modules": {"deps": b"N" * 100},
                          ".next": {"chunk": b"J" * 70}}},
        "tools": {"Cargo.toml": b"x", "target": {"artifact": b"C" * 390}},
        "docs": {"go.mod": b"x"},
    })
    age_tree(root)
    policy = CleanupPolicy(exclusions=("node_modules",))
    return root, policy


def _csv(target):
    with target.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_reviewable_rank_uses_policy_before_the_project_limit(build_workspace):
    workspace, policy = build_workspace
    inventory = ProjectInventory(scan(workspace).root, policy, location_limit=1)
    generated = inventory.collect(query=ProjectQuery(order="generated"), limit=1)
    review = inventory.collect(query=ProjectQuery(order="reviewable"), limit=1)
    assert generated.rows[0].node.name == "fresh"
    assert review.rows[0].node.name == "tools"
    assert review.totals == generated.totals and review.matched == generated.matched == 6
    assert review.totals.review_count == 3 and review.totals.review_size == 710
    assert review.totals.generated == 8810 and review.totals.git == 10000


@pytest.mark.parametrize("first_restricted", [False, True])
def test_review_only_limits_after_matching_and_index_reuse(build_workspace, first_restricted):
    workspace, policy = build_workspace
    inventory = ProjectInventory(scan(workspace).root, policy, location_limit=1)
    query = ProjectQuery(reviewable_only=True, order="reviewable")
    result = inventory.collect(query=ProjectQuery(reviewable_only=first_restricted), build_index=True)
    current = inventory.collect(query=query)
    assert current == result.index.collect(query=query)
    assert inventory.collect() == result.index.collect(query=ProjectQuery())
    assert current.count == 6 and current.matched == 4
    assert [row.node.name for row in current.rows] == ["tools", "outer", "rust", "web"]
    assert [row.included_in_totals for row in current.rows] == [True, True, False, False]
    assert current.totals.scopes == 2 and current.totals.location_count == current.totals.review_count == 3
    assert current.totals.review_size == 710 and current.totals.git == 10000 and current.totals.generated == 810
    outer = current.rows[1]
    assert outer.location_count == 2 and outer.reviewable.size == 320
    assert len(outer.locations) == 1 and outer.locations[0].node.name == "target"
    assert outer.locations[0].owner.name == "rust" and outer.locations[0].reviewable
    assert [node.name for node in outer.reviewable.nodes] == ["target", ".next"]
    for restriction in (ProjectQuery(kinds=("rust",), reviewable_only=True),
                        ProjectQuery(path="web", reviewable_only=True),
                        ProjectQuery(min_size=500, reviewable_only=True)):
        assert inventory.collect(query=restriction) == result.index.collect(query=restriction)


def test_disabled_or_partial_reviews_never_reappear_in_filtered_results(build_workspace):
    workspace, _policy = build_workspace
    root = scan(workspace).root
    disabled = CleanupPolicy((RuleSetting("build_output", False, 7),))
    for inventory in (ProjectInventory(root, disabled), ProjectInventory(root, partial=True)):
        result = inventory.collect(query=ProjectQuery(reviewable_only=True), build_index=True)
        assert result.count == 6 and not result.matched and not result.rows
        assert result.totals.size == result.totals.review_count == 0
        assert result.index.collect().matched == 6


def test_cancelling_while_collecting_a_large_candidate_group_never_opens_the_export(tmp_path, monkeypatch):
    root = Node(str(tmp_path), True, children=[])
    inventory = ProjectInventory(root, coverage=coverage_of(root))
    cancel = threading.Event()
    candidates = [Node(str(number), True, parent=root) for number in range(PACE_EVERY + 1)]
    group = CleanupGroup("build_output", candidates, 0, DETAILS["build_output"])
    monkeypatch.setattr("je_file_tree.core.projects.find_reviewable", lambda *_a, **_kw: [group])
    monkeypatch.setattr("je_file_tree.core.pacing.give_way", cancel.set)
    monkeypatch.setattr("je_file_tree.core.projects.location_writer",
                        lambda *_a, **_kw: pytest.fail("opened a cancelled export"))
    assert inventory.collect(cancel=cancel, locations_csv=tmp_path / "paths.csv") is None
    assert cancel.is_set()


@pytest.fixture
def oversized_project(tmp_path):
    # Visit the two largest build folders last. Every other candidate has the same size.
    total = 999 + 4100 + 2200
    root = Node(str(tmp_path / "mono"), True, size=total, modified=1_600_000_000, children=[])
    root.children.append(Node("package.json", False, parent=root))
    for number in range(1001):
        size = {0: 4100, 1: 2200}.get(number, 1)
        project = Node(str(number), True, size=size, parent=root, modified=1_600_000_000, children=[])
        folder = Node("target", True, size=size, parent=project, modified=1_600_000_000, children=[])
        folder.children.append(Node("bin", False, size=size, parent=folder))
        project.children.extend((Node("Cargo.toml", False, parent=project), folder))
        root.children.append(project)
    return root


def test_over_a_thousand_candidates_retain_the_largest_from_later_branches(oversized_project):
    root = oversized_project
    total = root.size
    result = ProjectInventory(root, location_limit=100).collect(query=ProjectQuery(order="reviewable"), limit=1)
    row, = result.rows
    retained = row.reviewable
    assert row.node is root and retained.count == 1001 and len(retained.nodes) == 1000
    assert sum(node.size for node in retained.nodes) == total - 1
    assert retained.size == result.totals.review_size == total
    assert [node.parent.name for node in retained.nodes[:4]] == ["0", "1", "1000", "999"]
    assert [item.node for item in row.locations] == list(retained.nodes[:100])


@pytest.mark.parametrize(("review_limit", "location_limit"), [(0, 0), (0, 2), (1, 2), (2, 1), (1000, 100)])
def test_review_limit_keeps_eligible_totals_locations_index_and_csv_independent(
        build_workspace, tmp_path, review_limit, location_limit):
    root, policy = build_workspace
    query = ProjectQuery(order="reviewable", reviewable_only=True)
    source = ProjectInventory(scan(root).root, policy, location_limit=location_limit, review_limit=review_limit)
    target = tmp_path / "eligible.csv"
    result = source.collect(query=query, build_index=True, locations_csv=target)
    assert result.index.collect(query=query) == result
    assert source.collect() == result.index.collect()
    assert result.totals.review_count == len(_csv(target)) == 3
    assert result.totals.review_size == sum(int(row["size_bytes"]) for row in _csv(target)) == 710
    parent = next(row for row in result.rows if row.node.name == "outer")
    assert parent.reviewable.count == parent.location_count == 2
    assert [n.name for n in parent.reviewable.nodes] == ["target", ".next"][:review_limit]
    assert [loc.node.name for loc in parent.locations] == ["target", ".next"][:location_limit]
    for name, entry in (("rust", "target"), ("web", ".next")):
        child = next(row for row in result.rows if row.node.name == name)
        assert child.reviewable.count == child.location_count == 1
        assert [node.name for node in child.reviewable.nodes] == [entry][:review_limit]
        assert [loc.node.name for loc in child.locations] == [entry][:location_limit]


@pytest.mark.parametrize("review_limit", [-1, 1001])
def test_review_limit_is_bounded(review_limit):
    with pytest.raises(ValueError, match="review limit"):
        ProjectInventory(Node("work", True), review_limit=review_limit)


def test_cli_lists_only_eligible_projects_and_streams_every_matching_path_once(
        build_workspace, tmp_path, capsys):
    workspace, policy = build_workspace
    path = tmp_path / "review.json"
    path.write_text(policy.dumps(), encoding="utf-8")
    locations, projects = tmp_path / "paths.csv", tmp_path / "projects.csv"
    args = ["projects", str(workspace), "--reviewable-only", "--sort", "reviewable", "--limit", "1",
            "--policy", str(path), "--locations", "1", "--locations-csv", str(locations), "--csv", str(projects)]
    assert cli.main(args) == cli.OK
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert (report["detected"], report["count"], report["listed"]) == (6, 4, 1)
    assert report["reviewable_only"] and report["sort"] == "reviewable"
    assert report["totals"]["reviewable_bytes"] == 710 and report["totals"]["location_count"] == 3
    assert report["entries"][0]["reviewable_bytes"] == 390
    assert report["entries"][0]["locations"][0]["reviewable"]
    assert {Path(row["path"]).name for row in _csv(projects)} == {"outer", "tools", "rust", "web"}
    rows = _csv(locations)
    assert len(rows) == 3 and sum(int(row["size_bytes"]) for row in rows) == 710
    assert all(row["reviewable"] == "1" for row in rows)
    assert {(Path(r["project_path"]).name, Path(r["owner_path"]).name) for r in rows} == {
        ("outer", "web"), ("outer", "rust"), ("tools", "tools")}
    assert cli.main(args[:args.index("--locations")]) == cli.OK
    short = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert short["entries"][0]["reviewable_bytes"] == 390 and short["totals"]["reviewable_bytes"] == 710
    assert "locations" not in short["entries"][0]
