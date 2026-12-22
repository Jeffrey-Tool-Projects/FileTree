"""Lazy AI and Git sidebar tabs survey recorded trees without disk I/O and share review/policy flows."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import make_tree
from test_cleanup import age_tree
from test_gui import _wait, window as window  # noqa: PLC0414
from je_file_tree.core.ai_usage import MODEL_KIND, TEMP_KIND, WORKTREE_KIND, ai_usage
from je_file_tree.core.cleanup import STALE_WORKTREES
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.git_usage import ACTIVE_WORKTREE, REPOSITORY, STALE_WORKTREE, SUBMODULE, git_usage
from je_file_tree.core.scanner import scan
from je_file_tree.gui.results_view import AI_TAB, GIT_TAB
from je_file_tree.gui.scan_worker import analyse


@pytest.fixture
def ai_and_git_tree(tmp_path: Path) -> Path:
    root = tmp_path / "dev"
    root.mkdir()
    make_tree(root, {
        ".claude": {
            "debug": {"old.log": b"d" * 200},
            "shell-snapshots": {"fresh.sh": b"s" * 50},
            "worktrees": {"old-wt": {".git": b"gitdir: D:/dev/repo/.git/worktrees/old-wt\n", "a.py": b"a" * 300}},
        },
        ".ollama": {"models": {"blobs": {"llama": b"m" * 500}}, "logs": {"app.log": b"l" * 40}},
        "repo": {
            ".git": {"HEAD": b"ref: refs/heads/main\n", "pack": b"p" * 400},
            "main.py": b"x" * 100,
            "vendor": {".git": b"gitdir: ../.git/modules/vendor\n", "lib.c": b"c" * 80},
        },
        "sibling-wt": {".git": b"gitdir: D:/dev/repo/.git/worktrees/sibling-wt\n", "app.py": b"w" * 250},
        "active-wt": {".git": b"gitdir: D:/dev/repo/.git/worktrees/active-wt\n", "app.py": b"n" * 120},
    })
    age_tree(root)
    os.utime(root / ".claude/shell-snapshots/fresh.sh", None)
    os.utime(root / "active-wt/app.py", None)
    return root


def test_ai_and_git_core_surveys_read_recorded_nodes_with_zero_disk_io(ai_and_git_tree: Path, monkeypatch) -> None:
    scanned = scan(ai_and_git_tree).root
    monkeypatch.setattr("os.open", lambda *_a, **_k: pytest.fail("survey must not open files"))
    monkeypatch.setattr("os.stat", lambda *_a, **_k: pytest.fail("survey must not stat disk"))
    ai = ai_usage(scanned)
    assert ai is not None
    by_name = {entry.node.name: entry for entry in ai.rows}
    assert by_name["models"].kind == MODEL_KIND
    assert not by_name["models"].reviewable
    assert by_name["debug"].kind == TEMP_KIND
    assert by_name["debug"].reviewable
    assert by_name["shell-snapshots"].kind == TEMP_KIND
    assert not by_name["shell-snapshots"].reviewable
    assert by_name["old-wt"].kind == WORKTREE_KIND
    assert by_name["old-wt"].reviewable
    git = git_usage(scanned)
    assert git is not None
    git_by_name = {entry.node.name: entry for entry in git.rows}
    assert git_by_name["repo"].kind == REPOSITORY
    assert git_by_name["repo"].git_size >= 400
    assert git_by_name["vendor"].kind == SUBMODULE
    assert not git_by_name["vendor"].reviewable
    assert git_by_name["sibling-wt"].kind == STALE_WORKTREE
    assert git_by_name["sibling-wt"].reviewable
    assert git_by_name["old-wt"].kind == STALE_WORKTREE
    assert git_by_name["old-wt"].reviewable
    assert git_by_name["active-wt"].kind == ACTIVE_WORKTREE
    assert not git_by_name["active-wt"].reviewable
    disabled = CleanupPolicy((RuleSetting(STALE_WORKTREES, False, 3),))
    git_disabled = git_usage(scanned, policy=disabled)
    assert git_disabled is not None
    assert not any(entry.reviewable for entry in git_disabled.rows)


def test_sidebar_ai_and_git_tabs_load_lazily_filter_and_navigate(window, qapp, ai_and_git_tree: Path) -> None:
    results = window.results
    results.show_outcome(analyse(scan(ai_and_git_tree)))
    assert not results.ai.busy, "AI tab stays idle until shown"
    assert results.ai.model.rowCount() == 0
    assert not results.git.busy, "Git tab stays idle until shown"
    assert results.git.model.rowCount() == 0
    results.tabs.setCurrentIndex(AI_TAB)
    _wait(qapp, lambda: not results.ai.busy and results.ai.model.rowCount() > 0)
    assert results.ai.review_button.isEnabled()
    results.ai.kind_filter.setCurrentIndex(results.ai.kind_filter.findData(MODEL_KIND))
    assert [results.ai.proxy.index(row, 0).data() for row in range(results.ai.proxy.rowCount())] == ["Ollama"]
    results.ai.kind_filter.setCurrentIndex(0)
    results.tabs.setCurrentIndex(GIT_TAB)
    _wait(qapp, lambda: not results.git.busy and results.git.model.rowCount() > 0)
    assert results.git.review_button.isEnabled()
    results.git.kind_filter.setCurrentIndex(results.git.kind_filter.findData(STALE_WORKTREE))
    stale_names = {results.git.proxy.index(row, 0).data() for row in range(results.git.proxy.rowCount())}
    assert stale_names == {"old-wt", "sibling-wt"}
    results.git._activate(results.git.proxy.index(0, 0))
    selected = results.selected_node()
    assert selected is not None
    assert selected.name in stale_names


def test_a_failed_reading_says_why_and_offers_try_again(window, qapp, tmp_path):
    from je_file_tree.gui.i18n import tr
    (tmp_path / "a.txt").write_bytes(b"a")
    window.results.show_outcome(analyse(scan(tmp_path)))
    panel = window.results.ai
    calls = []

    def broken(root, *, policy, partial, cancel):
        calls.append(root)
        if len(calls) == 1:
            raise OSError("the disk went away")
        return ai_usage(root, policy=policy, partial=partial, cancel=cancel)

    panel._survey_fn = broken
    window.results.tabs.setCurrentIndex(AI_TAB)  # showing the tab starts the (first, failing) reading
    _wait(qapp, lambda: not panel.busy and panel.retry_button.isVisibleTo(panel))
    assert panel.status.text() == tr("survey_failed", reason="the disk went away")
    panel.retry_button.click()
    _wait(qapp, lambda: not panel.busy and len(calls) == 2)
    assert not panel.retry_button.isVisibleTo(panel) and "the disk went away" not in panel.status.text()
