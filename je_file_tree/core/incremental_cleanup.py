"""Reuse cleanup results only across known, successful in-place folder refills."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace

from je_file_tree.core.cleanup import CleanupExpiry, CleanupGroup, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.node import Node


@dataclass(frozen=True, slots=True)
class CleanupAnalysis:
    """Published snapshot. Owners are captured before a refill can detach any old paths."""

    root: Node
    policy: CleanupPolicy | None
    groups: list[CleanupGroup]
    coverage: Coverage
    branches: dict[Node, Coverage]
    owners: dict[Node, Node]
    observed: float
    expires: float


def _branch(root: Node, node: Node) -> Node:
    while node.parent is not None and node.parent is not root:
        node = node.parent
    return node


def _reusable(root, policy, previous, changed, now):
    # Exclusion propagation follows parent identity, so an excluded root cannot be projected.
    if policy is not None and policy.excludes(root):
        return {}
    if (previous is None or previous.root is not root or previous.policy != policy
            or not previous.observed <= now < previous.expires or changed is None
            or root.path is None or root.error or root in changed or not previous.branches):
        return {}
    dirty = {_branch(root, folder) for folder in changed}
    if any(branch.parent is not root for branch in dirty):
        return {}
    # A Unity project scanned as the root has its version evidence outside Library.
    if any(branch.name.casefold() == "projectsettings" for branch in dirty):
        dirty.update(child for child in root.children if child.name.casefold() == "library")
    return {branch: data for branch, data in previous.branches.items()
            if branch not in dirty and branch.parent is root}


def _survey(root, cached, cancel):
    """Count the root once and propagate unsafe flags even from untouched branches."""
    branches = {}
    unsafe = set()
    known, skipped, denied, pending = 1, 0, 0, 0
    for child in root.children:
        if cancel.is_set():
            return None
        if child.error:
            unsafe.add(root)
        if not child.is_dir or child.is_link:
            continue
        part = cached.get(child) or coverage_of(child, cancel=cancel)
        if part is None:
            return None
        branches[child] = part
        known += part.known_folders
        skipped += part.skipped_folders
        denied += part.inaccessible_folders
        pending += part.pending_folders
        if child in part.unsafe:
            unsafe.add(root)
        unsafe.update(part.unsafe)
    return Coverage(root.size, known, skipped, denied, pending, frozenset(unsafe)), branches


def _combine(previous, fresh, cached):
    by_key = {group.key: group for group in fresh}
    for old in previous.groups:
        kept = [node for node in old.nodes if previous.owners[node] in cached]
        if not kept:
            continue
        current = by_key.get(old.key)
        if current:
            kept.extend(current.nodes)
        kept.sort(key=lambda node: -node.size)
        by_key[old.key] = replace(old, nodes=kept, size=sum(node.size for node in kept))
    return sorted(by_key.values(), key=lambda group: (-group.size, group.key))


def analyse_cleanup(root: Node, policy: CleanupPolicy | None, cancel: threading.Event, *,
                    previous: CleanupAnalysis | None = None, changed: tuple[Node, ...] | None = None,
                    now: float | None = None) -> CleanupAnalysis | None:
    """Use a root projection to preserve sibling evidence, full paths and scan-root exemptions.

    A changed root listing can affect every branch (e.g. .git or a project manifest).
    A caller without the exact set of successful refills must omit changed.
    """
    now = time.time() if now is None else now
    cached = _reusable(root, policy, previous, changed, now)
    if root.path is None or root.error:
        coverage, branches = coverage_of(root, cancel=cancel), {}
    else:
        survey = _survey(root, cached, cancel)
        if survey is None:
            return None
        coverage, branches = survey
    if coverage is None or cancel.is_set():
        return None
    scope = root
    expiry = CleanupExpiry()
    if cached and previous is not None:
        scope = replace(root, children=[child for child in root.children if child not in cached])
        expiry.include(previous.expires)
    groups = find_cleanup(scope, policy=policy, cancel=cancel, coverage=coverage, now=now, expiry=expiry)
    if groups is None or cancel.is_set():
        return None
    if cached and previous is not None:
        groups = _combine(previous, groups, cached)
    owners = {node: _branch(root, node) for group in groups for node in group.nodes}
    return CleanupAnalysis(root, policy, groups, coverage, branches, owners, now, expiry.deadline)
