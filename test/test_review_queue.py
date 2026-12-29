"""A queue retains explicit scan identities, never authority over paths from another scan."""

from dataclasses import replace
import os

from je_file_tree.core.duplicates import DuplicateGroup
from je_file_tree.core.node import Node
from je_file_tree.core.review_queue import ReviewQueue, Source
from je_file_tree.core.savings import estimate_savings
from je_file_tree.core.scanner import scan


def test_admission_report_counts_repeats_and_identifies_each_refused_entry(tmp_path):
    for name in ("first", "second", "third"):
        (tmp_path / name).touch()
    root = scan(tmp_path).root
    first, second, third = root.children
    queue = ReviewQueue(root)
    assert queue.add([first, second], Source.MEDIA) == 0
    first.snapshot = None
    nodes = [root, first, second, third, first, third]
    report = queue.add_with_result(iter(nodes), Source.RECLAIM)
    assert (report.added, report.existing) == (1, 2)
    assert report.rejected == (root, first, first)
    assert queue.add(nodes, Source.RECLAIM) == 3
    assert queue.plan().sources == {second: {Source.MEDIA, Source.RECLAIM}, third: {Source.RECLAIM}}
    assert queue.plan().rejected == [first]


def test_duplicate_sources_and_parent_child_overlap_keep_origins_and_order(tmp_path):
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder/item").write_bytes(b"abc")
    (tmp_path / "next").write_bytes(b"x")
    root = scan(tmp_path).root
    folder, other = root.children
    child = folder.children[0]
    queue = ReviewQueue(root)
    queue.add([child, other, child], Source.MEDIA)
    queue.add([child], Source.CLEANUP)
    assert queue.plan().sources == {child: {Source.MEDIA, Source.CLEANUP}, other: {Source.MEDIA}}
    queue.add([folder], Source.RECLAIM)
    plan = queue.plan()
    assert list(plan.sources) == [other, folder]
    assert plan.sources[folder] == {Source.MEDIA, Source.CLEANUP, Source.RECLAIM}
    assert estimate_savings(list(plan.sources), root=root).logical == 4
    queue.remove([folder])
    assert list(queue.plan().sources) == [other]


def test_root_foreign_and_changed_nodes_never_substitute_by_path(tmp_path):
    (tmp_path / "file").write_bytes(b"old")
    root = scan(tmp_path).root
    old = root.children[0]
    queue = ReviewQueue(root)
    foreign = scan(tmp_path).root.children[0]
    assert queue.add([root, foreign, Node("file", False), old], Source.MEDIA) == 3
    assert list(queue.plan().sources) == [old]
    old.snapshot = b"changed"
    assert queue.plan().rejected == [old]
    assert not queue.plan().sources
    root.children[0] = replace(old)
    assert queue.plan().rejected == [old]


def test_detached_or_renamed_entries_are_not_retargeted(tmp_path):
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder/item").touch()
    root = scan(tmp_path).root
    folder = root.children[0]
    child = folder.children[0]
    queue = ReviewQueue(root)
    queue.add([child], Source.CLEANUP)
    folder.name = "renamed"
    assert queue.plan().rejected == [child]
    folder.name = "folder"
    folder.children.clear()
    assert queue.plan().rejected == [child]


def test_hard_links_stay_distinct_but_data_is_reclaimed_only_once(tmp_path):
    (tmp_path / "first").write_bytes(b"x" * 4096)
    os.link(tmp_path / "first", tmp_path / "second")
    root = scan(tmp_path).root
    queue = ReviewQueue(root)
    queue.add(root.children[:1], Source.MEDIA)
    assert estimate_savings(list(queue.plan().sources)).recoverable_max == 0
    queue.add(root.children, Source.CLEANUP)
    assert len(queue.plan().sources) == 2
    assert estimate_savings(list(queue.plan().sources)).recoverable_max == root.children[0].allocated


def test_invalid_child_blocks_covering_folder_and_preserves_explicit_sibling(tmp_path):
    (tmp_path / "folder").mkdir()
    for name in ("first", "second"):
        (tmp_path / "folder" / name).write_bytes(b"data")
    root = scan(tmp_path).root
    folder = root.children[0]
    stale, wanted = folder.children
    queue = ReviewQueue(root)
    queue.add([stale], Source.CLEANUP)
    queue.add([wanted, folder], Source.RECLAIM)
    plan = queue.plan(cleanup=set())
    assert set(plan.rejected) == {stale, folder}
    assert list(plan.sources) == [wanted]
    queue.discard_rejected(plan)
    assert len(queue) == 1 and list(queue.plan().sources) == [wanted]


def test_missing_keeper_changed_group_or_ancestor_cannot_bypass_duplicate_review(tmp_path):
    (tmp_path / "folder").mkdir()
    for name in ("first", "second"):
        (tmp_path / "folder" / name).write_bytes(b"data")
    root = scan(tmp_path).root
    folder = root.children[0]
    kept, extra = folder.children
    group = DuplicateGroup(4, [kept, extra], kept)
    queue = ReviewQueue(root)
    assert queue.add([kept, extra], Source.DUPLICATES, [group]) == 1
    assert list(queue.plan([group]).sources) == [extra]
    assert queue.plan().rejected == [extra]
    assert queue.plan([replace(group, kept=extra)]).rejected == [extra]
    assert queue.add([folder], Source.RECLAIM, [group]) == 1
    assert not queue.plan().sources
    queue.add([folder], Source.CLEANUP)
    plan = queue.plan([group])
    assert folder in plan.rejected and folder not in plan.sources
    assert list(plan.sources) == [extra]
