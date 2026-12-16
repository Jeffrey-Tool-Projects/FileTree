"""Reuse cleanup results only across known, successful in-place folder refills."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from je_file_tree.core.cleanup import RULES, CleanupExpiry, CleanupGroup, find_cleanup
from je_file_tree.core.cleanup_index import CleanupIndex, RuleImpact, build_index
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
    index: CleanupIndex
    owners: dict[Node, Node]
    observed: float
    expires: float


def _branch(root: Node, node: Node) -> Node:
    while node.parent is not None and node.parent is not root:
        node = node.parent
    return node


def _rule_impact(old: CleanupPolicy | None, new: CleanupPolicy | None) -> RuleImpact | None:
    before = old or CleanupPolicy()
    after = new or CleanupPolicy()
    if before.app_days != after.app_days or before.exclusions != after.exclusions or before.custom != after.custom:
        return None
    impact = RuleImpact()
    for rule in RULES:
        if before.setting(rule.key) != after.setting(rule.key):
            impact.include(rule)
    return impact


def analyse_cleanup(root: Node, policy: CleanupPolicy | None, cancel: threading.Event, *,
                    previous: CleanupAnalysis | None = None, changed: tuple[Node, ...] | None = None,
                    now: float | None = None, progress: Callable[[int], None] | None = None) -> CleanupAnalysis | None:
    """Reclassify changed directories and all ancestors. Never infer changes from mtimes alone."""
    now = time.time() if now is None else now
    expiry = CleanupExpiry()
    prior = None
    impact = None
    if (previous is not None and previous.root is root
            and previous.observed <= now < previous.expires and changed is not None
            and all(folder.is_in(root) for folder in changed)):
        if previous.policy != policy and not changed:
            impact = _rule_impact(previous.policy, policy)
        if previous.policy == policy or impact is not None:
            prior = previous.index
            expiry.include(previous.expires)
    index = build_index(root, policy, cancel, previous=prior, changed=changed or (), impact=impact, progress=progress)
    if index is None:
        return None
    coverage = coverage_of(root, cancel=cancel, entries=index.entries)
    if coverage is None or cancel.is_set():
        return None
    groups = find_cleanup(root, policy=policy, cancel=cancel, coverage=coverage, now=now, expiry=expiry, index=index)
    if groups is None or cancel.is_set():
        return None
    index.refresh.clear()  # Drop old listings even for folders now hidden by a parent candidate.
    owners = {node: _branch(root, node) for group in groups for node in group.nodes}
    return CleanupAnalysis(root, policy, groups, coverage, index, owners, now, expiry.deadline)
