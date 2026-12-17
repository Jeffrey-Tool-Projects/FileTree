"""Incremental results must equal a fresh survey and paused tasks must always remain cancellable."""

from pathlib import Path
import threading

from PySide6.QtCore import Qt
import pytest

from test_change_watch_gui import _source
from test_cleanup import age_tree, home as home  # noqa: PLC0414
from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core import cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.duplicates import DuplicateProgress
from je_file_tree.core.incremental_cleanup import analyse_cleanup
from je_file_tree.core.pacing import TaskControl, stopped
from je_file_tree.core.refresh import kept_subfolders, refill
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui import folder_refresh
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.gui.scan_worker import CleanupWorker, DuplicatesWorker
from je_file_tree.gui.task_center import TaskCenter


def _find(root, name):
    return next(node for node in root.iter_nodes() if node.name == name)


def _analyse(root, policy=None, previous=None, changed=None):
    actual = analyse_cleanup(root, policy, threading.Event(), previous=previous, changed=changed)
    assert actual.coverage == coverage_of(root)
    assert actual.groups == cleanup.find_cleanup(root, policy=policy, now=actual.observed)
    return actual


def _refresh(folder):
    result = scan(folder.path, options=ScanOptions(keep=kept_subfolders(folder)))
    assert refill(folder, result.root) is not None


def test_deep_leaf_reuses_sibling_and_verifies_each_changed_file(tmp_path, monkeypatch):
    parent = tmp_path / "outer" / "same-parent"
    for folder in ("dirty", "sibling"):
        source = parent / folder
        source.mkdir(parents=True)
        for name in ("old.dmp", "data", "change.dmp", "keep.dmp"):
            (source / name).write_bytes(b"content")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    policy = CleanupPolicy(exclusions=("keep.dmp",))
    before = _analyse(root, policy)
    dirty = _find(root, "dirty")
    old = _find(dirty, "old.dmp")
    (parent / "dirty" / "change.dmp").write_bytes(b"modified bytes")
    _refresh(dirty)
    visited = []
    original = cleanup._file_match

    def classify(matcher, node, *args):
        visited.append(node.name)
        return original(matcher, node, *args)

    monkeypatch.setattr(cleanup, "_file_match", classify)
    after = analyse_cleanup(root, policy, threading.Event(), previous=before, changed=(dirty,))
    assert after.index.reused >= 1
    assert visited == ["change.dmp"]
    assert old not in after.owners and _find(dirty, "old.dmp") in after.owners
    assert after.groups == cleanup.find_cleanup(root, policy=policy, now=after.observed)
    assert after.coverage == coverage_of(root)
    assert not after.index.refresh


def test_git_ancestor_can_withdraw_and_restore_deep_worktree(tmp_path):
    child = tmp_path / "nested" / "checkout"
    child.mkdir(parents=True)
    (child / ".git").write_bytes(b"gitdir: /another/repo/.git/worktrees/example")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    before = _analyse(root)
    assert any(group.key == cleanup.STALE_WORKTREES for group in before.groups)
    marker = tmp_path / ".gitmodules"
    marker.touch()
    _refresh(root)
    after = _analyse(root, previous=before, changed=(root,))
    assert not any(group.key == cleanup.STALE_WORKTREES for group in after.groups)
    marker.unlink()
    _refresh(root)
    assert _analyse(root, previous=after, changed=(root,)).groups == before.groups


def test_project_change_and_exclusions_preserve_empty_ancestor_scope(tmp_path):
    project = tmp_path / "project"
    for path in (".godot/imported", "missing/empty", "other/ignored"):
        (project / path).mkdir(parents=True)
    (project / ".godot/imported" / "model").touch()
    age_tree(tmp_path)
    root = scan(tmp_path).root
    folder = _find(root, "project")
    policy = CleanupPolicy(exclusions=("ignored", "keep.dmp"))
    before = _analyse(root, policy)
    (project / "project.godot").touch()
    _refresh(folder)
    after = _analyse(root, policy, before, (folder,))
    assert any(g.key == "game_cache" for g in after.groups)
    (project / "project.godot").unlink()
    _refresh(folder)
    final = _analyse(root, policy, after, (folder,))
    assert all(g.key != "game_cache" for g in final.groups)
    assert _find(root, "other") not in final.owners
    assert _find(root, "missing") in final.owners


def test_paused_tasks_can_always_cancel_without_blocking_signal_poll():
    signal = TaskControl()
    signal.toggle()
    parked = threading.Event()
    observed = []

    def wait():
        parked.set()
        observed.append(stopped(signal))

    worker = threading.Thread(target=wait)
    worker.start()
    try:
        assert parked.wait(2)
        assert signal.paused and not signal.is_set() and not observed
        before = signal.elapsed
        assert signal.elapsed == before
    finally:
        signal.set()
        worker.join(2)
    assert observed == [True]
    assert not signal.paused and signal.is_set()


@pytest.mark.parametrize("kind", ["cleanup", "duplicates"])
def test_task_center_controls_current_job(window, qapp, tmp_path, kind):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    dialog = TaskCenter(window)
    try:
        if kind == "cleanup":
            panel = window.results.cleanup
            worker = CleanupWorker(root, panel)
            panel._current = worker
            worker.queued = False
            pause = dialog.clean_pause
        else:
            panel = window.results.duplicates
            worker = DuplicatesWorker(root, 1, panel)
            panel._worker = worker
            panel._progress = DuplicateProgress(3, 4, 6 << 30, 8 << 30)
            pause = dialog.dupe_pause
        dialog.refresh()
        if kind == "duplicates":
            assert dialog.dupe_progress.value() == 75
        pause.click()
        assert worker.control.paused
        pause.click()
        assert not worker.control.paused
        pause.click()
        worker.stop()
        dialog.refresh()
        assert not pause.isEnabled()
    finally:
        if kind == "cleanup":
            panel._current = None
        else:
            panel._worker = None
        dialog.close()


def test_mixed_notification_only_refills_material_changes(window, qapp, tmp_path, monkeypatch):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    same, changed = root.children
    (Path(changed.path) / "new.txt").touch()
    chosen = [(node, False) for node in (same, changed)]
    results = tuple(scan(node.path, options=ScanOptions(keep=kept_subfolders(node))) for node, _ in chosen)
    captured = []
    monkeypatch.setattr(window.results, "refill_folders", lambda rows: captured.extend(rows) or [])
    monkeypatch.setattr(window, "_start_analysis", lambda *args, **kwargs: None)
    folder_refresh._refreshed(window, chosen, results,
                              before=[folder_refresh._subfolders(node) for node, _ in chosen], linked=False)
    assert [node for node, _ in captured] == [changed]


def test_media_pause_blocks_at_safe_boundary_and_stops(window, qapp, tmp_path, monkeypatch):
    (tmp_path / "photo.jpg").write_bytes(b"synthetic")
    started = threading.Event()
    resume = threading.Event()

    def wait_for_pause():
        started.set()
        assert resume.wait(10)

    monkeypatch.setattr("je_file_tree.gui.media_distribution.refresh_video_probe", wait_for_pause)
    dialog = MediaDialog(scan(tmp_path).root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    try:
        dialog.read.click()
        _wait(qapp, started.is_set)
        dialog.pause.click()
        resume.set()
        assert dialog.worker.control.paused and dialog.progress_bar.isVisible()
        assert not dialog.worker.cancel.is_set()
        dialog.stop.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.pause.isHidden() and dialog.progress_bar.isHidden() and dialog.distribution is None
    finally:
        resume.set()
        dialog.reject()
        dialog.deleteLater()


def test_toggle_each_builtin_rule_rechecks_affected_folders_and_preserves_precedence(home):
    root = scan(home).root
    default = CleanupPolicy()
    before = _analyse(root, default)
    for key in cleanup.DETAILS:
        for enabled, age in ((False, 0), (True, 3600)):
            policy = CleanupPolicy(overrides=(RuleSetting(key, enabled, age),))
            if not enabled:
                changed = _analyse(root, policy, before, ())
                assert changed.index.reused > 0
                assert _analyse(root, default, changed, ()).groups == before.groups
            else:
                # A stale deadline must survive invalidation before the new threshold.
                _analyse(root, policy, before, ())
    excluded = _analyse(root, CleanupPolicy(exclusions=("Cache",)), before, ())
    assert not excluded.index.reused


def test_only_recheck_activity_of_affected_candidate_directories(tmp_path, monkeypatch):
    parent = tmp_path / "project"
    (parent / "target").mkdir(parents=True)
    (parent / "Cargo.toml").touch()
    (parent / "target" / "artifact").touch()
    (parent / "other").mkdir()
    age_tree(tmp_path)
    root = scan(tmp_path, options=ScanOptions(file_times=True)).root
    before = _analyse(root)
    target = _find(root, "target")
    assert target in before.index.inactive
    original = cleanup._inactive_candidates
    checked = []

    def inspect(found, *args):
        checked.extend(node for nodes in found.values() for node in nodes)
        return original(found, *args)

    monkeypatch.setattr(cleanup, "_inactive_candidates", inspect)
    other = _find(root, "other")
    (parent / "other" / "entry").touch()
    _refresh(other)
    after = analyse_cleanup(root, None, threading.Event(), previous=before, changed=(other,))
    assert target not in checked and target in after.index.inactive
    assert after.groups == cleanup.find_cleanup(root, now=after.observed)
    (parent / "target" / "new").touch()
    _refresh(target)
    final = _analyse(root, previous=after, changed=(target,))
    assert target not in final.index.inactive
