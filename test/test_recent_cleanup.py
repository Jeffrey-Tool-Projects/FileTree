"""Recorded recent access protects complete cleanup candidates, even with old modification dates."""

import os
import threading

import pytest

from conftest import make_tree
from test_cleanup import OLD, age_tree
from je_file_tree.core.cleanup import STALE_WORKTREES, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.custom_rules import CustomRule
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import ScanOptions, scan

NOW = OLD + 500 * 86400


@pytest.mark.parametrize("age, protected", [(1, True), (86399, True), (86400, False), (-60, True)])
def test_recorded_access_protects_whole_folder_and_single_files(tmp_path, age, protected):
    make_tree(tmp_path, {
        "AppData": {"Local": {"Temp": {"nested": {"active.dmp": b"x"}, "stale.dmp": b"old", "empty": {}}}},
        "active.dmp": b"x", "stale.dmp": b"old",
    })
    age_tree(tmp_path)
    for path in tmp_path.rglob("active.dmp"):
        os.utime(path, (NOW - age, OLD))
    tree = scan(tmp_path, options=ScanOptions(file_times=True)).root
    policy = CleanupPolicy((RuleSetting("crash_dumps", True, 0),))
    results = find_cleanup(tree, now=NOW, policy=policy)
    names = {g.key: sorted(n.name for n in g.nodes) for g in results}
    if protected:
        assert names == {"crash_dumps": ["stale.dmp"]}
        assert results[0].size == 3
    else:
        assert names == {"crash_dumps": ["active.dmp", "stale.dmp"], "temp": ["Temp"]}


def test_custom_cleanup_uses_captured_access_only(tmp_path):
    make_tree(tmp_path, {"AppCache": {"records": b"data"}, "backup.bak": b"data"})
    age_tree(tmp_path)
    for path in (tmp_path / "AppCache/records", tmp_path / "backup.bak"):
        os.utime(path, (NOW, OLD))
    policy = CleanupPolicy(custom=(CustomRule("Local", folders=("AppCache",), files=("*.bak",)),))
    without_times = scan(tmp_path).root
    with_times = scan(tmp_path, options=ScanOptions(file_times=True)).root
    age_tree(tmp_path)
    assert find_cleanup(with_times, now=NOW, policy=policy) == []
    group, = find_cleanup(without_times, now=NOW, policy=policy)
    assert {n.name for n in group.nodes} == {"AppCache", "backup.bak"}


def test_recent_access_inside_worktree_and_active_temp(tmp_path):
    make_tree(tmp_path, {
        "worktrees": {"branch": {".git": b"gitdir: D:/repo/.git/worktrees/branch\n", "source.py": b"x"}},
        "AppData": {"Local": {"Temp": {"active": b"x" * (1 << 20), "other": b"y" * (1 << 20)}}},
    })
    age_tree(tmp_path)
    temp = tmp_path / "AppData/Local/Temp"
    os.utime(temp, (NOW, NOW))
    for path in (temp / "active", tmp_path / "worktrees/branch/source.py"):
        os.utime(path, (NOW - 60, OLD))
    without_times = scan(tmp_path).root
    assert {g.key for g in find_cleanup(without_times, now=NOW)} == {STALE_WORKTREES, "temp"}
    root = scan(tmp_path, options=ScanOptions(file_times=True)).root
    group, = find_cleanup(root, now=NOW)
    assert group.key == "temp" and [node.name for node in group.nodes] == ["other"]


def test_cancel_during_recent_access_check_discards_candidates(tmp_path, monkeypatch):
    make_tree(tmp_path, {"AppData": {"Local": {"Temp": {"file": b"data"}}}})
    age_tree(tmp_path)
    root = scan(tmp_path, options=ScanOptions(file_times=True)).root
    cancel = threading.Event()

    def stop(_node):
        cancel.set()
        return OLD

    monkeypatch.setattr(Node, "accessed", property(stop))
    assert find_cleanup(root, now=NOW, cancel=cancel) is None
    assert cancel.is_set()
