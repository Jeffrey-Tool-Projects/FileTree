"""Recorded inventories distinguish generated data from policy-approved review targets."""

import threading

import pytest

from conftest import make_tree
from test_cleanup import age_tree
from je_file_tree.core.cleanup import RebuildableMatcher, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core import coverage as coverage_module
from je_file_tree.core.node import Node
from je_file_tree.core.projects import PROJECT_ORDERS, ProjectInventory, ProjectQuery, projects
from je_file_tree.core.scanner import ScanOptions, scan


@pytest.fixture
def project_tree(tmp_path):
    make_tree(tmp_path, {
        "專案": {"pyproject.toml": b"project", "main.py": b"source",
                 ".git": {"objects": {"object": b"git" * 10}},
                 ".venv": {"pyvenv.cfg": b"python", "lib": {"package.json": b"external"}},
                 "conda-env": {"conda-meta": {"package.json": b"meta"}, "runtime": b"conda"},
                 "environment.yml": b"env",
                 "nested": {"Cargo.toml": b"rust", "src.rs": b"source",
                            "target": {"binary": b"rust output"}}},
        "jvm": {"build.gradle": b"jvm", ".gradle": {"caches": {"data": b"gradle"}}},
        ".m2": {"repository": {"private-library": b"valuable"}},
        ".gradle": {"caches": {"custom": b"valuable"}},
        "standalone-env": {"pyvenv.cfg": b"python", "lib": {"package.json": b"external"}},
        "standalone-conda": {"conda-meta": {"package.json": b"meta"}},
        "AppData": {"Local": {"Docker": {"disk.vhdx": b"database"}}},
        "notes": {"target": {"goals.txt": b"keep"}, "venv": {"custom": b"keep"}},
    })
    age_tree(tmp_path)
    return scan(tmp_path).root


def _rows(root, **options):
    result = projects(root, **options)
    assert result is not None
    return {row.node.name: row for row in result.rows}


def test_shared_evidence_breakdown_and_nested_rows(project_tree, monkeypatch):
    def forbidden(*_args, **_kwargs):
        pytest.fail("project survey must not access the filesystem")
    monkeypatch.setattr("os.stat", forbidden)
    monkeypatch.setattr("os.scandir", forbidden)
    rows = _rows(project_tree)
    assert len(rows) == 8
    project = rows["專案"]
    assert project.kinds == ("conda", "git", "python") and project.git == 30
    assert project.generated == sum(node.size for node in project.reviewable.nodes)
    assert {node.name for node in project.reviewable.nodes} == {".venv", "conda-env", "target"}
    assert project.git + project.generated + project.other == project.node.size
    assert rows["nested"].generated < project.generated
    assert rows["jvm"].reviewable.nodes[0].name == ".gradle"
    for name in (".m2", ".gradle", "Docker", "standalone-env", "standalone-conda"):
        assert not rows[name].reviewable.nodes and rows[name].generated == 0
    assert "lib" not in rows and "notes" not in rows


def test_policy_age_and_stopped_scan_never_change_inventory(project_tree):
    baseline = _rows(project_tree)["專案"]
    disabled = CleanupPolicy((RuleSetting("build_output", False, 7),))
    for options in ({"policy": disabled}, {"partial": True}, {"policy": CleanupPolicy(exclusions=(".venv", "target",
                                                                                              "conda-env"))}):
        row = _rows(project_tree, **options)["專案"]
        assert row.generated == baseline.generated and not row.reviewable.nodes
    assert _rows(project_tree, partial=True)["專案"].incomplete
    venv = next(node for node in project_tree.iter_nodes() if node.name == ".venv")
    venv.modified = 4_000_000_000
    future = _rows(project_tree)["專案"]
    assert venv not in future.reviewable.nodes and future.generated == baseline.generated


def test_unreadable_generated_branch_is_incomplete_and_not_proposed(tmp_path):
    make_tree(tmp_path, {"project": {"package.json": b"{}", "node_modules": {"unread": {"secret": b"x"}}}})
    age_tree(tmp_path)
    root = scan(tmp_path, options=ScanOptions(exclude=("unread",))).root
    row = _rows(root)["project"]
    assert row.incomplete and not row.reviewable.nodes
    detail, = ProjectInventory(root, location_limit=1).collect().rows[0].locations
    assert detail.incomplete and not detail.reviewable


def test_project_locations_are_disjoint_and_the_preview_does_not_limit_totals(project_tree):
    query = ProjectQuery(("python",))
    source = ProjectInventory(project_tree, location_limit=10)
    report = source.collect(query=query, build_index=True)
    row, = report.rows
    assert [item.node.name for item in row.locations] == [".git", ".venv", "target", "conda-env"]
    assert sum(item.node.size for item in row.locations) == row.git + row.generated
    assert row.location_count == len(row.locations) == 4
    assert all(item.reviewable == (item.kind == "generated") and not item.incomplete for item in row.locations)
    assert row.reviewable.size == row.generated == report.totals.review_size
    assert report.index.collect(query=ProjectQuery(("rust",))) == source.collect(query=ProjectQuery(("rust",)))
    short, = ProjectInventory(project_tree, location_limit=1).collect(query=query).rows
    assert short.locations == row.locations[:1] and short.location_count == 4
    assert short.reviewable == row.reviewable
    assert not projects(project_tree, query=query).rows[0].locations


def test_policy_restricts_review_of_locations_but_keeps_all_known_bytes(project_tree):
    policy = CleanupPolicy(exclusions=("target",))
    query = ProjectQuery(("python",))
    report = ProjectInventory(project_tree, policy, location_limit=10).collect(query=query)
    row, = report.rows
    target = next(item for item in row.locations if item.node.name == "target")
    assert not target.reviewable and target.kind == "generated"
    assert row.reviewable.size == report.totals.review_size == row.generated - target.node.size
    partial = ProjectInventory(project_tree, partial=True, location_limit=10).collect(query=query)
    assert partial.totals.review_size == 0
    assert all(item.incomplete and not item.reviewable for item in partial.rows[0].locations)


@pytest.mark.parametrize("limit", [-1, 101])
def test_location_preview_has_a_fixed_upper_bound(project_tree, limit):
    with pytest.raises(ValueError, match="location limit"):
        ProjectInventory(project_tree, location_limit=limit)


def test_manifest_and_environment_evidence_cannot_be_directories_or_links(tmp_path):
    make_tree(tmp_path, {"false": {"pyproject.toml": {}, ".venv": {"pyvenv.cfg": b"x"}},
                         "wrong": {"pyproject.toml": b"x", ".venv": {"pyvenv.cfg": {}}}})
    age_tree(tmp_path)
    root = scan(tmp_path).root
    rows = _rows(root)
    assert "false" not in rows
    assert not rows["wrong"].generated
    false = next(node for node in root.children if node.name == "false")
    false.children[0].is_link = True
    assert not RebuildableMatcher().matches(next(child for child in false.children if child.name == ".venv"))
    assert not any(group.key == "build_output" for group in find_cleanup(root))


def test_equal_sizes_are_bounded_and_deep_paths_do_not_recurse():
    root = Node("/recorded", True, children=[])
    parent = root
    for _ in range(1200):
        child = Node("level", True, parent=parent, children=[])
        parent.children.append(child)
        parent = child
    for number in range(8):
        child = Node(str(number), True, size=2, parent=parent, children=[])
        child.children.append(Node("package.json", False, size=2, parent=child))
        parent.children.append(child)
    result = projects(root, limit=3)
    assert result.count == 8 and len(result.rows) == 3
    with pytest.raises(ValueError, match="positive"):
        projects(root, limit=0)


def test_cancellation_includes_coverage_inventory(project_tree, monkeypatch):
    cancel = threading.Event()
    calls = []
    def stop():
        calls.append(True)
        cancel.set()
    monkeypatch.setattr(coverage_module, "give_way", stop)
    assert projects(project_tree, cancel=cancel) is None
    assert len(calls) == 1


def test_review_entries_are_bounded_without_losing_total_count(tmp_path):
    root = Node(str(tmp_path / "recorded"), True, size=1002, modified=1_600_000_000, children=[])
    root.children.append(Node("package.json", False, parent=root))
    for number in range(1002):
        project = Node(str(number), True, size=1, modified=1_600_000_000, parent=root, children=[])
        manifest = Node("Cargo.toml", False, parent=project)
        target = Node("target", True, size=1, modified=1_600_000_000, parent=project, children=[])
        target.children.append(Node("output", False, size=1, parent=target))
        project.children.extend((manifest, target))
        root.children.append(project)
    result = ProjectInventory(root, location_limit=100).collect(limit=1)
    assert result.count == 1003
    assert result.rows[0].node is root
    assert result.rows[0].reviewable.count == 1002 and len(result.rows[0].reviewable.nodes) == 1000
    assert result.rows[0].reviewable.size == 1002 == result.rows[0].location_count == result.totals.review_size
    assert len(result.rows[0].locations) == 100
    assert [item.node for item in result.rows[0].locations] == list(result.rows[0].reviewable.nodes[:100])


def test_protected_builds_remain_in_project_totals_without_a_review_target(project_tree, monkeypatch):
    from je_file_tree.core import cleanup_risk
    from je_file_tree.core.custom_rules import Guard
    from je_file_tree.core.protected import PROGRAMS, Protection

    baseline = _rows(project_tree)["jvm"]
    assert baseline.reviewable.count == 1
    guard = Guard([Protection(baseline.node.path, PROGRAMS)])
    monkeypatch.setattr(cleanup_risk, "Guard", lambda: guard)
    row = _rows(project_tree)["jvm"]
    assert row.generated == baseline.generated and not row.reviewable.count


def test_manifests_share_known_generated_evidence_without_classifying_generic_build_folders(tmp_path):
    examples = {
        "cmake": ("CMakeLists.txt", "cmake-build-debug"),
        "dart": ("pubspec.yaml", ".dart_tool"),
        "elixir": ("mix.exs", "_build"),
        "ocaml": ("dune-project", "_build"),
        "haskell": ("stack.yaml", ".stack-work"),
        "swift": ("Package.swift", ".build"),
        "zig": ("build.zig", ".zig-cache"),
        "jvm": ("settings.gradle.kts", ".gradle"),
    }
    make_tree(tmp_path, {kind: {manifest: b"x", generated: {"data": b"1234"}, "build": {"data": b"123"}}
                         for kind, (manifest, generated) in examples.items()})
    root = scan(tmp_path).root
    rows = _rows(root)
    assert rows.keys() == examples.keys()
    for kind, row in rows.items():
        assert row.kinds == (kind,) and row.other == 4 and row.generated == 4
        assert not row.reviewable.count


def test_language_evidence_needs_regular_files_and_explicit_extensions(tmp_path):
    make_tree(tmp_path, {"dotnet": {"App.CSPROJ": b"", "Lib.fsproj": b"", "Obj": {"private": b"keep"}},
                         "go": {"go.work": b"", "go.mod": b"", "vendor": {"custom": b"keep"}},
                         "ruby": {"Gemfile": b"", "build": {"file": b"keep"}},
                         "php": {"composer.json": b"", "vendor": {"file": b"keep"}},
                         "ide": {"App.slnx": b"", "Native.vcxproj": b""},
                         "invalid": {"App.csproj.bak": b"", "go.mod": {}, ".csproj": b"", "foo.fsproj": b"",
                                     "fake.sln": b""}})
    age_tree(tmp_path)
    root = scan(tmp_path).root
    for child in next(n for n in root.children if n.name == "invalid").children:
        if child.name == "foo.fsproj":
            child.is_link = True
        if child.name == "fake.sln":
            child.error = "unreadable"
    rows = _rows(root)
    assert rows.keys() == {"dotnet", "go", "ruby", "php", "ide"}
    for name, row in rows.items():
        assert row.kinds == ("visual_studio" if name == "ide" else name,)
        assert not row.generated and not row.reviewable.count


def test_a_store_used_as_the_scan_root_is_recognised_without_claiming_disposable_bytes(tmp_path):
    make_tree(tmp_path, {".m2": {"repository": {"pom.xml": b"keep"}},
                         ".gradle": {"caches": {"build.gradle": b"keep"}},
                         "AppData": {"Local": {"Docker": {"db": b"keep"}}}})
    virtual = Node("", True, children=[])
    for folder, kind in ((".m2", "maven_store"), (".gradle", "gradle_store"), ("AppData/Local/Docker", "docker_store")):
        root = scan(tmp_path / folder).root
        result = projects(root)
        assert result.count == 1 and result.rows[0].kinds == (kind,)
        assert result.totals.size == result.totals.other == 4 and not result.totals.review_count
        root.parent = virtual
        virtual.children.append(root)
    assert projects(virtual).totals.scopes == 3


def test_project_filters_apply_before_ranking_and_overlapping_matches_are_counted_once(tmp_path):
    make_tree(tmp_path, {"mono": {"go.work": b"1", ".git": b"git",
                                  "nested": {"package.json": b"2", "lib": {"go.mod": b"3"}},
                                  "module": {"go.mod": b"4"}},
                         "independent": {"go.mod": b"5", "src": b"6"},
                         "output": {"Package.swift": b"7", ".build": {"data": b"out"}},
                         "extra": {"plain": b"unrelated"}})
    root = scan(tmp_path).root
    one = projects(root, limit=1, query=ProjectQuery(order="generated"))
    assert one.count == one.matched == 6 and [row.node.name for row in one.rows] == ["output"]
    assert one.totals.scopes == 3 and one.totals.git == one.totals.generated == 3
    assert one.totals.size == 13 and one.totals.other == 7
    go = projects(root, limit=1, query=ProjectQuery(kinds=("go",)))
    assert go.matched == 4 and go.totals.scopes == 2 and go.totals.size == 9
    assert go.rows[0].node.name == "mono" and go.rows[0].git == 3
    nested = projects(root, query=ProjectQuery(kinds=("node", "go"), path="NESTED"))
    assert nested.matched == 2 and nested.totals.scopes == 1 and nested.totals.size == 2
    floor = projects(root, query=ProjectQuery(min_size=4, kinds=("swift", "go"), order="other"))
    assert floor.matched == 2 and floor.totals.size == 11
    assert [row.node.name for row in floor.rows] == ["mono", "output"]
    assert projects(root, query=ProjectQuery(path="none")).totals.size == 0
    for options in ({"order": "bad"}, {"kinds": ("no-such-kind",)}, {"min_size": -1}):
        with pytest.raises(ValueError):
            ProjectQuery(**options)


def test_share_ranking_surfaces_a_small_project_with_a_large_generated_fraction(tmp_path):
    make_tree(tmp_path, {"small": {"package.json": b"1", "node_modules": {"pkg": b"x" * 99}},
                         "large": {"go.mod": b"x" * 600, "cache": {"__pycache__": {"a.pyc": b"p" * 400}},
                                   "docs": {"__pycache__": {"notes": b"keep"}}},
                         "empty": {"Cargo.toml": b""}})
    root = scan(tmp_path).root
    size = projects(root, query=ProjectQuery(order="generated"), limit=1)
    ratio = projects(root, query=ProjectQuery(order="generated-share"), limit=1)
    assert size.rows[0].node.name == "large" and ratio.rows[0].node.name == "small"
    assert size.rows[0].generated == 400 and size.rows[0].other == 604
    assert ratio.rows[0].generated_share == 0.99 and ratio.totals == size.totals
    assert _rows(root)["empty"].generated_share == 0


def test_repeated_filters_rerank_all_accounts_and_recompute_the_outermost_matches(project_tree, monkeypatch):
    inventory = ProjectInventory(project_tree)
    initial = inventory.collect(query=ProjectQuery(kinds=("rust",)), build_index=True, limit=1)
    assert initial.index is not None and initial.matched == 1 and initial.rows[0].included_in_totals
    assert projects(project_tree).index is None
    queries = [ProjectQuery(order=order) for order in PROJECT_ORDERS]
    queries.extend([ProjectQuery(kinds=("rust",)), ProjectQuery(kinds=("python", "rust")),
                    ProjectQuery(path="nested"), ProjectQuery(min_size=20), ProjectQuery(path="nowhere")])
    expected = [inventory.collect(query=query, limit=2) for query in queries]
    monkeypatch.setattr("je_file_tree.core.projects.find_reviewable",
                        lambda *_args, **_kwargs: pytest.fail("repeated policy analysis"))
    for query, direct in zip(queries, expected, strict=True):
        result = initial.index.collect(query=query, limit=2)
        assert result == direct and result.index is initial.index
    cancel = threading.Event()
    cancel.set()
    assert initial.index.collect(cancel=cancel) is None
    with pytest.raises(ValueError, match="positive"):
        initial.index.collect(limit=0)


@pytest.mark.parametrize("bound", ["_INDEX_LIMIT", "_INDEX_REVIEW_LIMIT"])
def test_large_inventory_discards_the_entire_optional_index_and_preserves_results(project_tree, monkeypatch, bound):
    monkeypatch.setattr("je_file_tree.core.projects." + bound, 1)
    inventory = ProjectInventory(project_tree)
    result = inventory.collect(build_index=True, limit=2)
    assert result.index is None and result == inventory.collect(limit=2)


def test_project_index_keeps_ancestor_coverage_when_the_middle_project_does_not_match(tmp_path):
    make_tree(tmp_path, {"workspace": {"go.work": b"x", "lib": {"Cargo.toml": b"y",
                                                                "api": {"go.mod": b"abc"}}}})
    inventory = ProjectInventory(scan(tmp_path).root)
    index = inventory.collect(build_index=True).index
    selected = index.collect(query=ProjectQuery(kinds=("go",)))
    assert selected.matched == 2 and selected.totals.size == 5
    assert [(row.node.name, row.included_in_totals) for row in selected.rows] == [("workspace", True), ("api", False)]
    assert index.collect(query=ProjectQuery(path="api")).totals.size == 3
