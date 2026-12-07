"""Recorded inventory of Git repositories, linked worktrees and submodules (zero disk I/O)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from je_file_tree.core.cleanup import (
    DETAILS,
    STALE_WORKTREES,
    _GIT_NAME_LENGTH,
    _GITDIR_LIMIT,
    _MIN_GITDIR_SIZE,
    _WORKTREE_CONTAINERS,
    _parts,
    _policy_boundaries,
)
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way

STALE_WORKTREE = "stale_worktree"
ACTIVE_WORKTREE = "active_worktree"
REPOSITORY = "repository"
SUBMODULE = "submodule"
_ROW_LIMIT = 1000
_DAY = 86400.0


@dataclass(frozen=True, slots=True)
class GitEntry:
    """One Git repository, linked worktree or submodule recorded in the scan."""

    node: Node
    kind: str
    git_size: int
    reviewable: bool
    complete: bool


@dataclass(frozen=True, slots=True)
class GitSummary:
    """Bounded Git entries largest first, with complete repository and worktree counts."""

    rows: list[GitEntry]
    count: int
    worktree_count: int
    stale_count: int
    stale_size: int


def git_usage(root: Node, *, policy: CleanupPolicy | None = None, partial: bool = False,
              now: float | None = None, cancel: threading.Event | None = None) -> GitSummary | None:
    """Survey Git repos, linked worktrees and submodules from recorded nodes only; None if cancelled."""
    coverage = coverage_of(root, cancel=cancel)
    if coverage is None:
        return None
    blocked, omitted = _policy_boundaries(root, policy, cancel)
    if cancel is not None and cancel.is_set():
        return None
    now_value = time.time() if now is None else now
    setting = policy.setting(STALE_WORKTREES) if policy is not None else None
    enabled = True if setting is None else setting.enabled
    cutoff = now_value - (DETAILS[STALE_WORKTREES].minimum_age if setting is None else setting.minimum_age) * _DAY
    found: list[GitEntry] = []
    stack: list[tuple[Node, tuple[str, ...], bool, bool]] = (
        [(child, _parts(child.path), True, False) for child in root.children
         if child.is_dir and not child.is_link and child.error is None]
        if root.path is None else [(root, _parts(root.path), True, False)]
    )
    while stack:
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        folder, parts, is_root, inside_repo = stack.pop()
        git_node, has_gitmodules = _git_marker(folder)
        next_inside = inside_repo or has_gitmodules
        if git_node is not None:
            can_clean = not partial and folder not in blocked and folder not in omitted and coverage.can_clean(folder)
            if git_node.is_dir:
                found.append(GitEntry(folder, REPOSITORY, git_node.size, False, can_clean))
                next_inside = True
            elif _MIN_GITDIR_SIZE <= git_node.size <= _GITDIR_LIMIT:
                in_container = any(part in _WORKTREE_CONTAINERS for part in parts[-3:-1])
                if in_container or not inside_repo:
                    stale = 0 < folder.modified <= cutoff
                    kind = STALE_WORKTREE if stale else ACTIVE_WORKTREE
                    reviewable = stale and enabled and can_clean and not is_root
                    found.append(GitEntry(folder, kind, git_node.size, reviewable, can_clean))
                    continue
                found.append(GitEntry(folder, SUBMODULE, git_node.size, False, can_clean))
                next_inside = True
        for child in folder.children:
            if not child.is_dir or child.is_link or child.error is not None:
                continue
            if child is git_node:
                continue
            if child.children:
                stack.append((child, (*parts, child.name.casefold()), False, next_inside))
    found.sort(key=lambda entry: (-entry.node.size, entry.kind, entry.node.name.casefold()))
    worktrees = [entry for entry in found if entry.kind in (STALE_WORKTREE, ACTIVE_WORKTREE)]
    stale_rows = [entry for entry in found if entry.kind == STALE_WORKTREE]
    return GitSummary(
        found[:_ROW_LIMIT],
        len(found),
        len(worktrees),
        len(stale_rows),
        sum(entry.node.size for entry in stale_rows),
    )


def _git_marker(folder: Node) -> tuple[Node | None, bool]:
    git_node: Node | None = None
    has_gitmodules = False
    for child in folder.children:
        if child.is_link or child.error is not None or not child.name.startswith("."):
            continue
        if len(child.name) == _GIT_NAME_LENGTH and child.name.casefold() == ".git":
            git_node = child
        elif not child.is_dir and child.name.casefold() == ".gitmodules":
            has_gitmodules = True
    return git_node, has_gitmodules
