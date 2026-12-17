"""Differential checks against a complete survey, including detached and newly eligible entries."""

import os
import threading

from test_cleanup import OLD, age_tree, home as home  # noqa: PLC0414

from je_file_tree.core import cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.incremental_cleanup import analyse_cleanup
from je_file_tree.core.refresh import refill
from je_file_tree.core.scanner import scan


def _check(result):
    assert result.coverage == coverage_of(result.root)
    full = cleanup.find_cleanup(result.root, policy=result.policy, now=result.observed)

    def members(groups):
        return [(g.key, g.details, g.size, set(g.nodes)) for g in groups]

    assert members(result.groups) == members(full)


def _child(folder, name):
    return next(item for item in folder.children if item.name == name)


def test_nested_refill_skips_unrelated_folders_and_keeps_rules(home, monkeypatch):
    root = scan(home).root
    cancel = threading.Event()
    policy = CleanupPolicy(exclusions=("setup.tmp",))
    before = analyse_cleanup(root, policy, cancel)
    _check(before)
    notes = _child(_child(root, "Projects"), "notes")
    (home / "Projects/notes/Cargo.toml").touch()
    age_tree(home / "Projects/notes")
    assert refill(notes, scan(notes.path).root) is not None
    visited = []
    original = cleanup._visit

    def visit(folder, *args):
        visited.append(folder.name)
        return original(folder, *args)

    monkeypatch.setattr(cleanup, "_visit", visit)
    after = analyse_cleanup(root, policy, cancel, previous=before, changed=(notes,))
    assert "Projects" in visited and "AppData" not in visited
    assert any(node.name == "target" and node.parent is notes for g in after.groups for node in g.nodes)
    _check(after)
    # Removal must not retain references to the detached old target.
    replaced = _child(notes, "target")
    refill(notes, scan(notes.path).root)
    final = analyse_cleanup(root, policy, cancel, previous=after, changed=(notes,))
    assert replaced not in final.owners
    _check(final)


def test_protection_and_coverage_follow_changes(home):
    root = scan(home).root
    cancel = threading.Event()
    previous = analyse_cleanup(root, None, cancel)
    branch = _child(root, "Empty")
    for problem in ("unreadable", None):
        branch.children[0].error = problem
        previous = analyse_cleanup(root, None, cancel, previous=previous, changed=(branch,))
        _check(previous)
        assert (branch in previous.owners) == (problem is None)
    for policy in (CleanupPolicy(exclusions=(str(home),)), CleanupPolicy()):
        previous = analyse_cleanup(root, policy, cancel, previous=previous, changed=(branch,))
        _check(previous)
        previous = analyse_cleanup(root, policy, cancel, previous=previous, changed=(branch,))
        _check(previous)
    cancel.set()
    assert analyse_cleanup(root, None, cancel, previous=previous, changed=(branch,)) is None


def test_age_boundary_and_clock_rollback_invalidate_untouched_branch(tmp_path):
    (tmp_path / "keep").mkdir()
    (tmp_path / "keep/old.dmp").write_bytes(b"dump")
    (tmp_path / "changed").mkdir()
    age_tree(tmp_path)
    root = scan(tmp_path).root
    dirty = _child(root, "changed")
    cancel = threading.Event()
    previous = None
    for days in (29, 30, 31, 28):
        previous = analyse_cleanup(root, None, cancel, previous=previous, changed=(dirty,), now=OLD + days * 86400)
        _check(previous)
        assert any(g.key == "crash_dumps" for g in previous.groups) == (days >= 30)


def test_removing_newest_file_reduces_ancestor_modified(tmp_path):
    deep = tmp_path / "parent" / "deep"
    deep.mkdir(parents=True)
    age_tree(tmp_path)
    latest = deep / "latest"
    latest.touch()
    root = scan(tmp_path).root
    parent = _child(root, "parent")
    latest.unlink()
    os.utime(deep, (OLD, OLD))
    refill(_child(parent, "deep"), scan(deep).root)
    assert parent.modified == _child(scan(tmp_path).root, "parent").modified == OLD


def test_noop_listing_requires_unchanged_file_identity(tmp_path):
    from je_file_tree.core.refresh import unchanged_listing

    path = tmp_path / "one"
    path.write_bytes(b"data")
    old = scan(tmp_path).root
    fresh = scan(tmp_path).root
    assert unchanged_listing(old, fresh)
    fresh.children[0].snapshot = None
    assert not unchanged_listing(old, fresh)
    path.write_bytes(b"new!")
    assert not unchanged_listing(old, scan(tmp_path).root)


def test_removing_project_marker_withdraws_sibling_shader_cache(tmp_path):
    shader = tmp_path / "Library/ShaderCache"
    shader.mkdir(parents=True)
    (shader / "data").write_bytes(b"compiled")
    settings = tmp_path / "ProjectSettings"
    settings.mkdir()
    marker = settings / "ProjectVersion.txt"
    marker.touch()
    age_tree(tmp_path)
    root = scan(tmp_path).root
    cancel = threading.Event()
    before = analyse_cleanup(root, None, cancel)
    assert any(group.key == "game_cache" for group in before.groups)
    marker.unlink()
    folder = _child(root, settings.name)
    refill(folder, scan(settings).root)
    after = analyse_cleanup(root, None, cancel, previous=before, changed=(folder,))
    _check(after)
    assert not any(group.key == "game_cache" for group in after.groups)


def test_shallow_refresh_withdraws_recently_touched_empty_child(tmp_path):
    from je_file_tree.core.refresh import kept_subfolders, unchanged_listing
    from je_file_tree.core.scanner import ScanOptions

    child = tmp_path / "empty"
    child.mkdir()
    age_tree(tmp_path)
    root = scan(tmp_path).root
    assert cleanup.find_cleanup(root)
    os.utime(child)
    fresh = scan(tmp_path, options=ScanOptions(keep=kept_subfolders(root))).root
    assert not unchanged_listing(root, fresh)
    assert refill(root, fresh) == {"empty"}
    assert not cleanup.find_cleanup(root)


def test_nested_gpu_cache_update_cannot_reuse_clean_result(tmp_path):
    cache = tmp_path / ".nv/ComputeCache"
    nested = cache / "0"
    nested.mkdir(parents=True)
    (cache / "index").write_bytes(b"index")
    (nested / "ab12").write_bytes(b"data")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    cancel = threading.Event()
    before = analyse_cleanup(root, None, cancel)
    _check(before)
    group, = before.groups
    assert group.key == "cuda_jit"
    branch = _child(group.nodes[0], "0")
    (nested / "source.cu").write_bytes(b"keep")
    age_tree(tmp_path)
    assert refill(branch, scan(nested).root) is not None
    after = analyse_cleanup(root, None, cancel, previous=before, changed=(branch,))
    _check(after)
    assert not after.groups
