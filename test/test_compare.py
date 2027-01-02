"""Comparing a scan with one saved earlier."""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
from pathlib import Path

import pytest

from je_file_tree.core import compare as comparison, export
from je_file_tree.core.compare import SavedScanError, compare, compare_saved, folder_key, load_saved
from je_file_tree.core.formatting import format_change
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan


def _saved(tmp_path: Path, folder: Path) -> Path:
    target = tmp_path / "before.json"
    export.export_json(scan(folder).root, target)
    return target


@pytest.mark.parametrize(("is_dir", "is_link"), [(False, False), (True, True), (False, True)])
@pytest.mark.parametrize("breakdown", [False, True])
@pytest.mark.parametrize("depth", [None, 1])
def test_failed_entry_hides_only_its_own_previous_branch(is_dir, is_link, breakdown, depth):
    root = Node("live", True, size=7, children=[])
    root.children.extend([Node("dist", is_dir, parent=root, error="unreadable", is_link=is_link),
                          Node("source", True, size=7, parent=root)])
    totals = {"": 117, "dist": 100, "dist/assets": 90, "dist-old": 12, "source": 5}
    prior = comparison.SavedScan("old", "", {
        key: comparison.SavedFolder(key, size, key.count("/") + 1 if key else 0) for key, size in totals.items()
    })
    changes = compare(root, prior, max_depth=depth, breakdown=breakdown)
    assert [(row.path, row.change) for row in changes] == [("source", 2), ("dist-old", -12)]


@pytest.mark.parametrize("blocked", [False, True])
def test_deep_missing_branch_checks_the_nearest_observed_ancestor_once(blocked, monkeypatch):
    root = Node("live", True, children=[])
    root.children.append(Node("x" if blocked else "other", True, error="unknown", parent=root))
    folders = {"": comparison.SavedFolder("", 1)}
    key = "x"
    for depth in range(1, 1201):
        folders[key] = comparison.SavedFolder(key, 1, depth)
        key += "/x"
    prior = comparison.SavedScan("old", "", folders)
    lookups = []
    missing = comparison._missing_below_error
    monkeypatch.setattr(comparison, "_missing_below_error", lambda *args: lookups.append(args[0]) or missing(*args))
    changes = compare(root, prior)
    assert len(changes) == (0 if blocked else 1200)
    assert lookups == (["x/x"] if blocked else ["x"])


def test_shared_prefix_does_not_cross_siblings_or_require_preordered_input():
    root = Node("live", True, children=[])
    root.children.append(Node("x", True, error="unknown", parent=root))
    paths = ("", "x", "x/a", "x/a/b", "xtra", "x/a2", "xtra/y/z", "x/a/b/z", "xtra/y")
    prior = comparison.SavedScan("old", "", {
        key: comparison.SavedFolder(key, 1, key.count("/") + 1 if key else 0) for key in paths
    })
    assert {row.path for row in compare(root, prior)} == {"xtra", "xtra/y", "xtra/y/z"}


@pytest.mark.parametrize("breakdown", [False, True])
def test_new_subtrees_under_partial_baselines_reuse_only_their_own_ancestor(breakdown, monkeypatch):
    folders = {"": comparison.SavedFolder("", 10), "src": comparison.SavedFolder("src", 10, 1)}
    prior = comparison.SavedScan("old", "", folders, partial=True, omissions=frozenset({"src"}))
    root = Node("live", True, size=20, children=[])
    for name in ("src", "src-lib"):
        parent = Node(name, True, size=10, parent=root, children=[])
        root.children.append(parent)
        for _ in range(600):
            child = Node("nested", True, size=10, parent=parent, children=[])
            parent.children.append(child)
            parent = child
    queries = []
    missing = comparison._missing_below_error
    monkeypatch.setattr(comparison, "_missing_below_error", lambda *args: queries.append(args[0]) or missing(*args))
    changes = compare(root, prior, breakdown=breakdown)
    assert len(changes) == 601 and all(row.path.split("/")[0] == "src-lib" for row in changes)
    assert set(queries) == {"src/nested", "src-lib"} and len(queries) == 2


def test_a_saved_scan_reads_back(sample_tree: Path, tmp_path: Path) -> None:
    saved = load_saved(_saved(tmp_path, sample_tree))
    assert saved.root == str(sample_tree)
    assert saved.saved[:2] == "20", "when it was saved, as an ISO date"
    assert saved.size == 1000
    assert {folder.path for folder in saved.folders.values()} == {"", "photos", "code", "code/empty"}


@pytest.mark.parametrize("cancellable", [False, True])
def test_loaded_scan_keeps_its_own_identity_separate_from_the_recorded_folders(sample_tree, tmp_path, cancellable):
    path = _saved(tmp_path, sample_tree)
    other = tmp_path / "copy.json"
    shutil.copyfile(path, other)
    saved = load_saved(path, cancel=threading.Event() if cancellable else None)
    assert saved == load_saved(other)
    assert "before.json" not in repr(saved)
    assert saved.source.path == os.path.realpath(path)
    assert os.path.samestat(saved.source.info, path.stat())
    moved = path.rename(tmp_path / "moved.json")
    with pytest.raises(ValueError, match="different file"):
        export.check_report_target(str(moved), [saved.source])
    export.check_report_target(str(other), [saved.source])


def test_expected_identity_is_checked_before_decoding_without_limits(sample_tree, tmp_path):
    path = _saved(tmp_path, sample_tree)
    expected = path.stat()
    assert load_saved(path, expected=expected).size == 1000
    other = tmp_path / "other.json"
    other.write_text("invalid JSON", encoding="utf-8")
    os.replace(other, path)
    with pytest.raises(SavedScanError, match="replaced"):
        load_saved(path, expected=expected)


def test_selected_scan_requires_the_same_resolved_name_before_opening(sample_tree, tmp_path, monkeypatch):
    path = _saved(tmp_path, sample_tree)
    selected = comparison.select_scan_input(path)
    alias = tmp_path / "other.json"
    try:
        alias.hardlink_to(path)
    except OSError as error:
        pytest.skip(f"hard links unavailable: {error}")
    assert alias.samefile(path)
    monkeypatch.setattr(comparison, "open", lambda *_a, **_kw: pytest.fail("opened another path"), raising=False)
    with pytest.raises(SavedScanError, match="replaced"):
        load_saved(alias, expected=selected)


@pytest.mark.parametrize("mode", ["plain", "limited", "cancellable"])
def test_saved_scan_checks_the_open_file_even_without_an_earlier_listing(sample_tree, tmp_path, monkeypatch, mode):
    path = _saved(tmp_path, sample_tree)
    other = tmp_path / "copy.json"
    shutil.copyfile(path, other)
    replacement = other.stat()
    monkeypatch.setattr(os, "fstat", lambda _fd: replacement)
    with pytest.raises(SavedScanError, match="replaced"):
        load_saved(path, max_bytes=path.stat().st_size if mode == "limited" else None,
                   cancel=threading.Event() if mode == "cancellable" else None)


def test_saved_scan_requires_a_regular_file_before_opening(tmp_path):
    with pytest.raises(SavedScanError, match="regular scan file"):
        load_saved(tmp_path)


def test_relative_scan_outside_the_working_directory_keeps_its_identity(sample_tree, tmp_path, monkeypatch):
    path = _saved(tmp_path, sample_tree).rename(tmp_path / "已儲存的掃描")
    monkeypatch.chdir(sample_tree)
    saved = load_saved(Path("..") / path.name)
    assert saved.size == 1000
    assert saved.source.path == os.path.realpath(path)
    assert os.path.samestat(saved.source.info, path.stat())


def test_loading_keeps_logical_bytes_and_legacy_depth_in_an_incomplete_combined_scan(tmp_path):
    target = tmp_path / "combined.json"
    root = {"name": "", "virtual": True, "size": 7, "allocated": 4096, "accounted_size": 3,
            "accounted_allocated": 2048, "files": 4, "modified": "2025-01-02",
            "children": [{"name": "/mnt/photos", "size": 7, "folders": 2}]}
    document = {"format": export.JSON_FORMAT, "root": root, "saved": "2025-01-03", "history": {"incomplete": True}}
    target.write_text(json.dumps(document), encoding="utf-8")
    saved = load_saved(target)
    assert saved.root is None and saved.partial and saved.saved == document["saved"]
    assert saved.size == 7 and saved.max_depth == 1
    assert {folder.path for folder in saved.folders.values()} == {"", "/mnt/photos"}


def test_growth_new_and_gone_folders(sample_tree: Path, tmp_path: Path) -> None:
    saved = load_saved(_saved(tmp_path, sample_tree))
    (sample_tree / "photos" / "c.jpg").write_bytes(b"j" * 300)
    (sample_tree / "music").mkdir()
    (sample_tree / "music" / "song.mp3").write_bytes(b"m" * 700)
    shutil.rmtree(sample_tree / "code" / "empty")
    (sample_tree / "notes.txt").unlink()
    changes = compare(scan(sample_tree).root, saved)
    summary = [(change.path, change.before, change.after) for change in changes]
    assert summary == [
        ("", 1000, 1900),         # +900
        ("music", None, 700),      # new
        ("photos", 250, 550),      # +300
        ("code/empty", 0, None),   # gone
    ]
    assert [change.change for change in changes] == [900, 700, 300, 0]
    assert changes[1].node is not None
    assert changes[1].node.name == "music"
    assert changes[3].node is None


def test_nothing_changed_lists_nothing(sample_tree: Path, tmp_path: Path) -> None:
    saved = load_saved(_saved(tmp_path, sample_tree))
    assert compare(scan(sample_tree).root, saved) == []


def test_offline_changes_preserve_sign_and_distinguish_absent_from_empty(tmp_path):
    old = Node("old", True, size=12, children=[Node("a", True, size=12), Node("empty", True)])
    new = Node("new", True, size=9, children=[Node("b", True, size=9), Node("new-empty", True)])
    target = tmp_path / "scan.json"
    export.export_json(old, target)
    before = load_saved(target)
    export.export_json(new, target)
    after = load_saved(target)
    changes = compare_saved(before, after)
    assert [(row.path, row.before, row.after) for row in changes] == [
        ("b", None, 9), ("empty", 0, None), ("new-empty", None, 0), ("", 12, 9), ("a", 12, None),
    ]
    assert all(row.node is None for row in changes)
    assert compare_saved(before, before) == []
    assert [row.change for row in compare_saved(before, after, max_depth=0)] == [-3]
    with pytest.raises(ValueError):
        compare_saved(before, after, max_depth=-1)


def test_offline_combined_scans_match_sources_independently(tmp_path):
    root = Node("", True, size=10, children=[])
    for name, size in (("/mnt/photo", 2), ("/mnt/video", 8)):
        source = Node(name, True, size=size, parent=root)
        source.children = [Node("work", True, size=size, parent=source)]
        root.children.append(source)
    target = tmp_path / "combined.json"
    export.export_json(root, target)
    before = load_saved(target)
    root.children.reverse()
    for source, size in zip(root.children, [3, 7], strict=True):
        source.size = source.children[0].size = size
    export.export_json(root, target)
    after = load_saved(target)
    assert [(row.path, row.change) for row in compare_saved(before, after)] == [
        ("/mnt/photo", 5), ("/mnt/photo/work", 5), ("/mnt/video", -5), ("/mnt/video/work", -5),
    ]
    assert [(row.path, row.change) for row in compare_saved(before, after, breakdown=True)] == [
        ("/mnt/photo/work", 5), ("/mnt/video/work", -5),
    ]
    assert [(row.path, row.change) for row in compare_saved(before, after, breakdown=True, max_depth=1)] == [
        ("/mnt/photo", 5), ("/mnt/video", -5),
    ]
    export.export_json(root.children[0], target)
    with pytest.raises(SavedScanError):
        compare_saved(after, load_saved(target))


def test_breakdown_uses_direct_sizes_even_when_a_parent_total_stays_the_same(tmp_path):
    source = tmp_path / "source"
    project = source / "project"
    nested = project / "photos"
    nested.mkdir(parents=True)
    (project / "file").write_bytes(b"12345")
    target = tmp_path / "scan.json"
    export.export_json(scan(source).root, target)
    before = load_saved(target)
    (project / "file").rename(nested / "file")
    (source / "new").write_bytes(b"12")
    export.export_json(scan(source).root, target)
    after = load_saved(target)

    rows = compare_saved(before, after, breakdown=True)
    assert [(row.path, row.before, row.after) for row in rows] == [
        ("project/photos", 0, 5), ("", 0, 2), ("project", 5, 0),
    ]
    assert sum(row.change for row in rows) == after.size - before.size == 2
    assert compare_saved(before, after, breakdown=True, max_depth=1) == [rows[1]]
    assert [(row.path, row.before, row.after) for row in compare_saved(before, after, breakdown=True, max_depth=0)] == [
        ("", 5, 7),
    ]


def test_breakdown_rejects_an_orphan_folder():
    missing = comparison.SavedScan("old", "", {
        "": comparison.SavedFolder("", 5), "gone/photos": comparison.SavedFolder("gone/photos", 5, 2),
    })
    with pytest.raises(SavedScanError, match="parent"):
        compare_saved(missing, missing, breakdown=True)


def test_breakdown_reuses_index_keys_across_combined_source_boundaries(tmp_path):
    target = tmp_path / "combined.json"
    leaf = {"name": "Child", "size": 4}
    branch = {"name": "Album", "size": 7, "children": [leaf]}
    source = {"name": "/mnt/Photos", "size": 10, "children": [branch]}
    root = {"name": "", "size": 10, "virtual": True, "children": [source]}
    target.write_text(json.dumps({"format": export.JSON_FORMAT, "root": root}), encoding="utf-8")
    saved = load_saved(target)
    direct = comparison._direct_sizes(saved, None, None)
    indexed = {key: key for key in saved.folders}
    assert {saved.folders[key].path: size for key, size in direct.items()} == {
        "": 0, "/mnt/Photos": 3, "/mnt/Photos/Album": 3,
    }
    assert all(key is indexed[key] for key in direct)


@pytest.mark.parametrize("new_parent", ["images", "photo", "photos/sub"])
def test_reusing_a_record_under_another_key_cannot_hide_a_missing_parent(tmp_path, new_parent):
    root = tmp_path / "tree"
    (root / "photos" / "child").mkdir(parents=True)
    saved = load_saved(_saved(tmp_path, root))
    saved.folders[f"{new_parent}/child"] = saved.folders.pop("photos/child")
    with pytest.raises(SavedScanError, match="parent"):
        compare_saved(saved, saved, breakdown=True)


def test_breakdown_only_attributes_combined_bytes_to_visible_sources(tmp_path):
    root = Node("", True, size=8)
    root.children = [Node("/mnt/photos", True, size=6, parent=root)]
    target = tmp_path / "invalid.json"
    export.export_json(root, target)
    invalid = load_saved(target)
    with pytest.raises(SavedScanError, match="sources"):
        compare_saved(invalid, invalid, breakdown=True)
    assert compare_saved(invalid, invalid, breakdown=True, max_depth=0) == []


@pytest.mark.parametrize("depth", [0, 1])
@pytest.mark.parametrize("legacy", [False, True])
def test_limited_exports_compare_only_recorded_levels(sample_tree, tmp_path, depth, legacy):
    target = tmp_path / "limited.json"
    root = scan(sample_tree).root
    export.export_json(root, target, depth)
    if legacy:
        document = json.loads(target.read_text(encoding="utf-8"))
        document.pop("max_depth", None)
        target.write_text(json.dumps(document), encoding="utf-8")
    saved = load_saved(target)
    assert compare(root, saved) == []
    assert saved.max_depth == depth
    (sample_tree / "code" / "empty" / "new.txt").write_bytes(b"new")
    (sample_tree / "added").mkdir()
    changes = compare(scan(sample_tree).root, saved)
    expected = [("", 3), ("code", 3), ("added", 0)] if depth else [("", 3)]
    assert [(change.path, change.change) for change in changes] == expected


def test_explicit_depth_applies_even_when_the_old_tree_was_empty(tmp_path):
    source = tmp_path / "data"
    source.mkdir()
    target = tmp_path / "root.json"
    export.export_json(scan(source).root, target, 0)
    (source / "new").mkdir()
    assert compare(scan(source).root, load_saved(target)) == []


@pytest.mark.parametrize("reverse", [True, False])
def test_old_omissions_with_errors_still_reveal_the_last_saved_level(tmp_path, reverse):
    target = tmp_path / "old.json"
    last = {"name": "visible", "size": 1, "folders": 1, "error": "hidden entries omitted"}
    children = [{"name": "a", "size": 2, "folders": 1}, {"name": "b", "size": 1, "children": [last]}]
    root = {"name": "data", "size": 3, "children": children[::-1] if reverse else children}
    target.write_text(json.dumps({"format": export.JSON_FORMAT, "root": root}), encoding="utf-8")
    assert load_saved(target).max_depth == 2


def test_explicit_depth_must_match_omitted_descendants(sample_tree, tmp_path):
    target = tmp_path / "limited.json"
    export.export_json(scan(sample_tree).root, target, 1)
    document = json.loads(target.read_text(encoding="utf-8"))
    document["max_depth"] = 2
    target.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(SavedScanError, match="depth"):
        load_saved(target)


@pytest.mark.parametrize("depth", [-1, True, "2", 0, 1.5])
def test_invalid_or_contradictory_depth_is_refused(tmp_path, sample_tree, depth):
    target = _saved(tmp_path, sample_tree)
    document = json.loads(target.read_text(encoding="utf-8"))
    document["max_depth"] = depth
    target.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(SavedScanError, match="depth"):
        load_saved(target)


def test_folder_keys_ignore_the_separator_and_trailing_slashes() -> None:
    assert folder_key("a\\b/") == folder_key("a/b") == folder_key("/a/b")


@pytest.mark.parametrize("text", ["".join(map(chr, range(1, 128))), "A/B\\Ci", "ß-Σ-İ-K", "檔案/次層", "bad\udcff"])
def test_lookup_keys_follow_native_normalization_for_names_and_paths(text):
    component = os.path.normcase(text)
    assert comparison.child_key("", text) == component
    assert comparison.child_key("base", text) == f"base/{component}"
    assert comparison.child_key("", text, virtual=True) == component + "\0"
    assert folder_key(text) == os.path.normcase(text.replace("\\", "/").strip("/")).replace("\\", "/")


@pytest.mark.parametrize("limit", [True, -1, 1.5, float("nan")])
def test_saved_scan_limit_is_a_non_negative_whole_number(tmp_path, sample_tree, limit):
    with pytest.raises(SavedScanError, match="limit"):
        load_saved(_saved(tmp_path, sample_tree), max_bytes=limit)


def test_capped_read_refuses_a_change_even_if_the_extra_byte_is_whitespace(tmp_path, sample_tree, monkeypatch):
    target = _saved(tmp_path, sample_tree)
    listed = target.stat()
    with target.open("ab") as stream:
        stream.write(b" ")
    monkeypatch.setattr(os, "fstat", lambda _fd: listed)
    with pytest.raises(SavedScanError, match="changed"):
        load_saved(target, max_bytes=listed.st_size)


def test_cancelled_comparison_does_not_open_a_missing_file_or_return_partial_changes(tmp_path):
    event = threading.Event()
    event.set()
    with pytest.raises(comparison.ComparisonCancelledError):
        load_saved(tmp_path / "absent.json", cancel=event)
    with pytest.raises(comparison.ComparisonCancelledError):
        compare(Node("current", True), comparison.SavedScan("old", "", {}), cancel=event)


def test_cancellation_during_json_decoding_stops_before_indexing(tmp_path, sample_tree, monkeypatch):
    target = _saved(tmp_path, sample_tree)
    event = threading.Event()
    loads = json.loads

    def interrupt(number):
        event.set()
        return int(number)

    def decode(text, **kwargs):
        loads(text, parse_int=interrupt, **kwargs)
        pytest.fail("finished decoding the document after cancellation")

    monkeypatch.setattr(json, "loads", decode)
    with pytest.raises(comparison.ComparisonCancelledError):
        load_saved(target, cancel=event)


def test_interrupted_indexing_discards_the_saved_scan(tmp_path, sample_tree, monkeypatch):
    target = _saved(tmp_path, sample_tree)
    event = threading.Event()
    monkeypatch.setattr(comparison, "give_way", event.set)
    with pytest.raises(comparison.ComparisonCancelledError):
        load_saved(target, cancel=event)


def test_cancel_can_interrupt_the_pass_over_disappeared_folders():
    event = threading.Event()

    class RemovedFolders(dict):
        def items(self):
            yield "first", comparison.SavedFolder("first", 1)
            event.set()
            yield "second", comparison.SavedFolder("second", 2)
            pytest.fail("continued after cancellation")

    saved = comparison.SavedScan("old", "", RemovedFolders())
    with pytest.raises(comparison.ComparisonCancelledError):
        compare(Node("current", True), saved, cancel=event)


def test_first_change_can_be_read_without_collecting_removals():
    class EarlierFolders(dict):
        def items(self):
            pytest.fail("the caller stopped before the removals pass")

    old = comparison.SavedScan("old", "", EarlierFolders({"": comparison.SavedFolder("", 1)}))
    new = comparison.SavedScan("new", "", {"": comparison.SavedFolder("", 2)})
    root = Node("current", True, size=2)
    cancel = threading.Event()
    offline = comparison.iter_saved_changes(old, new, cancel=cancel)
    assert next(offline).change == 1
    cancel.set()
    with pytest.raises(comparison.ComparisonCancelledError):
        next(offline)
    cancel.clear()
    changes = comparison.iter_changes(root, old, cancel=cancel)
    assert next(changes).change == 1
    cancel.set()
    with pytest.raises(comparison.ComparisonCancelledError):
        next(changes)


def test_saved_comparison_skips_removals_when_all_old_folders_still_exist():
    class EarlierFolders(dict):
        def items(self):
            pytest.fail("revisited the old index after matching every key")

    kept = comparison.SavedFolder("kept", 0, 1)
    old = comparison.SavedScan("old", "", EarlierFolders({"kept": kept}))
    new = comparison.SavedScan("new", "", {"kept": kept, "added": comparison.SavedFolder("added", 0, 1)})
    assert list(comparison.iter_saved_changes(old, new)) == [comparison.FolderChange("added", None, None, 0)]


@pytest.mark.parametrize("stop", [False, True])
def test_saved_comparison_stops_at_the_last_removal(stop):
    class EarlierFolders(dict):
        def items(self):
            yield "gone", self["gone"]
            pytest.fail("continued reading after the last removal")

    kept = comparison.SavedFolder("kept", 0, 1)
    earlier = EarlierFolders({"gone": comparison.SavedFolder("gone", 5, 1), "kept": kept})
    old = comparison.SavedScan("old", "", earlier)
    new = comparison.SavedScan("new", "", {"kept": kept, "added": comparison.SavedFolder("added", 0, 1)})
    cancel = threading.Event()
    rows = comparison.iter_saved_changes(old, new, cancel=cancel)
    assert next(rows) == comparison.FolderChange("added", None, None, 0)
    assert next(rows) == comparison.FolderChange("gone", None, 5, None)
    if stop:
        cancel.set()
    with pytest.raises(comparison.ComparisonCancelledError if stop else StopIteration):
        next(rows)


def test_cancelling_during_a_breakdown_stops_before_the_first_result(monkeypatch):
    saved = comparison.SavedScan("data", "", {"": comparison.SavedFolder("", 0)})
    cancel = threading.Event()
    monkeypatch.setattr(comparison, "give_way", cancel.set)
    with pytest.raises(comparison.ComparisonCancelledError):
        next(comparison.iter_saved_changes(saved, saved, breakdown=True, cancel=cancel))


def test_cancelling_a_breakdown_during_removals_drops_later_rows(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    empty = load_saved(_saved(tmp_path, source))
    (source / "one").mkdir()
    (source / "two").mkdir()
    larger = load_saved(_saved(tmp_path, source))
    cancel = threading.Event()
    rows = comparison.iter_saved_changes(larger, empty, breakdown=True, cancel=cancel)
    assert next(rows).after is None
    cancel.set()
    with pytest.raises(comparison.ComparisonCancelledError):
        next(rows)


def test_cancelled_offline_comparison_discards_empty_and_sorted_results(monkeypatch):
    cancel = threading.Event()
    old = comparison.SavedScan("old", "", {})
    new = comparison.SavedScan("new", "", {"": comparison.SavedFolder("", 5)})
    cancel.set()
    with pytest.raises(comparison.ComparisonCancelledError):
        compare_saved(old, old, cancel=cancel)
    cancel.clear()

    def stop_sort(row):
        cancel.set()
        return row.change

    monkeypatch.setattr(comparison, "_change_order", stop_sort)
    with pytest.raises(comparison.ComparisonCancelledError):
        compare_saved(old, new, cancel=cancel)


def test_a_literal_backslash_in_an_exported_name_never_becomes_a_folder_level(tmp_path):
    target = tmp_path / "scan.json"
    literal = Node(r"a\b", True, size=7)
    nested = Node("a", True, size=7, children=[Node("b", True, size=7)])
    export.export_json(Node("linux", True, size=7, children=[literal]), target)
    before = load_saved(target)
    current = Node("copy", True, size=7, children=[nested])
    export.export_json(current, target)
    after = load_saved(target)
    expected = {("a", None, 7), ("a/b", None, 7), (r"a\b", 7, None)}
    for changes in (compare(current, before), compare_saved(before, after)):
        assert {(row.path, row.before, row.after) for row in changes} == expected
    assert {(row.path, row.before, row.after) for row in compare_saved(before, after, breakdown=True)} == {
        ("a", None, 0), ("a/b", None, 7), (r"a\b", 7, None),
    }
    export.export_json(Node("both", True, size=14, children=[literal, nested]), target)
    assert len(load_saved(target).folders) == 4


def test_virtual_total_is_distinct_from_posix_root(tmp_path):
    root = Node("", True, size=7)
    root.children = [Node("/", True, size=5, parent=root), Node("/mnt", True, size=2, parent=root)]
    target = tmp_path / "combined.json"
    export.export_json(root, target)
    saved = load_saved(target)
    assert saved.size == 7 and len(saved.folders) == 3
    assert compare(root, saved) == []


def test_ambiguous_saved_paths_are_refused(tmp_path):
    target = tmp_path / "duplicate.json"
    children = [{"name": "same", "size": 1}, {"name": "same", "size": 2}]
    target.write_text(json.dumps({"format": export.JSON_FORMAT,
                                  "root": {"name": "root", "size": 3, "children": children}}), encoding="utf-8")
    with pytest.raises(SavedScanError, match="ambiguous"):
        load_saved(target)


@pytest.mark.parametrize(("content", "reason"), [
    ("not json", "Expecting value"),
    (json.dumps({"format": "other", "root": {}}), "not a FileTree scan"),
    (json.dumps({"format": "file-tree/1"}), "no root folder"),
    (json.dumps({"format": "file-tree/1", "root": {"name": "C:\\x", "size": "big"}}), "no valid size"),
    (json.dumps({"format": "file-tree/1", "root": {"name": "C:\\x", "size": True}}), "no valid size"),
    (json.dumps({"format": "file-tree/1", "root": {"name": "C:\\x", "size": -1}}), "no valid size"),
    (json.dumps({"format": "file-tree/1", "root": {"name": "C:\\x", "size": 1, "children": {}}}), "invalid children"),
    (json.dumps({"format": "file-tree/1", "root": {"name": "C:\\x", "size": 1, "children": [{"size": 1}]}}),
     "without a name"),
])
def test_what_is_not_a_saved_scan_is_refused_with_the_reason(tmp_path: Path, content: str, reason: str) -> None:
    target = tmp_path / "scan.json"
    target.write_text(content, encoding="utf-8")
    with pytest.raises(SavedScanError, match=reason):
        load_saved(target)


def test_a_deep_export_reads_back_without_changing_the_recursion_limit(tmp_path: Path) -> None:
    depth = 8192
    limit = sys.getrecursionlimit()
    root = parent = Node("root", True, size=7, children=[])
    for _ in range(depth):
        child = Node("x", True, size=7, children=[], parent=parent)
        parent.children.append(child)
        parent = child
    target = tmp_path / "deep.json"
    export.export_json(root, target)
    saved = load_saved(target, cancel=threading.Event())
    assert sys.getrecursionlimit() == limit
    assert saved.root == "root" and saved.size == 7 and len(saved.folders) == depth + 1
    leaf = "/".join(["x"] * depth)
    assert saved.folders[leaf] == comparison.SavedFolder(leaf, 7, depth)


def _exhaust_decoder_stack(text, **kwargs):
    raise RecursionError


def test_nested_retry_uses_the_checked_input_even_if_the_file_is_replaced(tmp_path, monkeypatch):
    target = tmp_path / "scan.json"
    moved = tmp_path / "original.json"
    root = {"virtual": True, "name": "", "size": 8, "children": [
        {"name": "/A", "size": 8, "allocated": 10, "children": [{"name": 'a"b\\c資料', "size": 3, "folders": 1}]}]}
    document = {"format": export.JSON_FORMAT, "root": root, "saved": "today",
                "history": {"incomplete": True}, "extra": [False, None, [], {}, -1.25]}
    text = json.dumps(document, indent=2).replace('"size": 8', '"size": 0, "size": 8')
    target.write_text(text, encoding="utf-8")
    expected = load_saved(target)

    def replace(text, **kwargs):
        target.rename(moved)
        target.write_text("replacement", encoding="utf-8")
        raise RecursionError

    monkeypatch.setattr(json, "loads", replace)
    saved = load_saved(target, expected=target.stat())
    assert saved == expected
    assert saved.source.path == os.path.realpath(target)
    assert os.path.samestat(saved.source.info, moved.stat())
    with pytest.raises(ValueError, match="different file"):
        export.check_report_target(str(moved), [saved.source])


@pytest.mark.parametrize("extra", ["[1,]", "[1 2]", "[1}", "{1:2}", '{"k"2}', '{"k":3,}', "[1", "[\u00a0]", "[]}{"])
def test_nested_retry_rejects_invalid_json_even_in_unused_fields(tmp_path, monkeypatch, extra):
    target = tmp_path / "scan.json"
    target.write_text('{"format":"file-tree/1","root":{"name":"a","size":1},"extra":' + extra + '}', encoding="utf-8")
    monkeypatch.setattr(json, "loads", _exhaust_decoder_stack)
    with pytest.raises(SavedScanError) as error:
        load_saved(target)
    assert isinstance(error.value.__cause__, json.JSONDecodeError)


@pytest.mark.parametrize("start", ['{"children":[{"size":123,"children":[', '{"extra":[0,123,'])
def test_nested_retry_can_stop_before_closing_the_first_object(tmp_path, monkeypatch, start):
    target = tmp_path / "scan.json"
    target.write_text(start + "456", encoding="utf-8")
    cancel = threading.Event()
    raw_decode = json.JSONDecoder.raw_decode

    def interrupt(decoder, text, idx=0):
        value, end = raw_decode(decoder, text, idx)
        if value == 123:
            cancel.set()
        assert value != 456, "continued decoding after cancellation"
        return value, end

    monkeypatch.setattr(json, "loads", _exhaust_decoder_stack)
    monkeypatch.setattr(json.JSONDecoder, "raw_decode", interrupt)
    with pytest.raises(comparison.ComparisonCancelledError):
        load_saved(target, cancel=cancel)


def test_only_nested_retry_budgets_expanded_paths_including_pending_siblings(tmp_path, monkeypatch):
    target = tmp_path / "scan.json"
    root = {"name": "root", "size": 2, "children": [{"name": "one", "size": 1}, {"name": "two", "size": 1}]}
    target.write_text(json.dumps({"format": export.JSON_FORMAT, "root": root}), encoding="utf-8")
    monkeypatch.setattr(comparison, "_MAX_NESTED_PATH_BYTES", sys.getsizeof("one", 12))
    assert len(load_saved(target).folders) == 3
    monkeypatch.setattr(json, "loads", _exhaust_decoder_stack)
    with pytest.raises(SavedScanError, match="folder paths"):
        load_saved(target)
    root["children"].pop()
    target.write_text(json.dumps({"format": export.JSON_FORMAT, "root": root}), encoding="utf-8")
    assert len(load_saved(target).folders) == 2
    root.update(name="", virtual=True)
    target.write_text(json.dumps({"format": export.JSON_FORMAT, "root": root}), encoding="utf-8")
    with pytest.raises(SavedScanError, match="folder paths"):
        load_saved(target)


def test_folders_nested_past_the_parser_are_refused_not_raised(tmp_path: Path) -> None:
    depth = 100_000
    target = tmp_path / "deep.json"
    target.write_text('{"format": "file-tree/1", "root": ' + '{"name": "a", "size": 1, "children": [' * depth
                      + ']}' * depth + '}', encoding="utf-8")
    with pytest.raises(SavedScanError, match="nested too deeply"):
        load_saved(target)


def test_overlong_json_integer_is_a_saved_scan_error(tmp_path: Path) -> None:
    limit = sys.get_int_max_str_digits()
    if not limit:
        pytest.skip("Integer digit limit disabled")
    target = tmp_path / "integer.json"
    target.write_text("9" * (limit + 1), encoding="utf-8")
    with pytest.raises(SavedScanError):
        load_saved(target)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SavedScanError):
        load_saved(tmp_path / "missing.json")


def test_format_change_shows_the_sign() -> None:
    assert (format_change(1536), format_change(-1536), format_change(0)) == ("+1.5 KB", "−1.5 KB", "0 B")
