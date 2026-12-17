"""Split the current scan's matches into reviewable candidates and protected reference rows."""

from __future__ import annotations

from dataclasses import dataclass, replace
import threading

from je_file_tree.core.cleanup import CleanupGroup, CleanupRisk, find_cleanup, private_path
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.custom_rules import Guard
from je_file_tree.core.node import PACE_EVERY, Node
from je_file_tree.core.pacing import give_way, stopped


# A repeated Guard pass over 5,000 files took 151 ms on Windows (2026-12-15).
# Keep only current-tab path decisions across live batches. Never reuse candidate identities or approval.
_LIMIT = 100_000


@dataclass(frozen=True, slots=True)
class PathDecisions:
    """Bounded results of the path-only guard. File membership and rule eligibility remain independent."""

    guard: Guard
    held: dict[str, bool]


@dataclass(frozen=True, slots=True)
class CleanupScope:
    """Protected matches may explain storage use but never count towards cleanup totals."""

    candidates: list[CleanupGroup]
    protected: list[CleanupGroup]
    decisions: PathDecisions


def find_reviewable(root: Node, *, policy: CleanupPolicy | None, cancel: threading.Event | None,
                    coverage: Coverage | None = None, now: float | None = None) -> list[CleanupGroup] | None:
    """Apply the same current path protections to reports, previews and renewed reviews as the panel."""
    groups = find_cleanup(root, policy=policy, cancel=cancel, coverage=coverage, now=now)
    if groups is None:
        return None
    scope = partition_matches(groups, cancel)
    return scope.candidates if scope is not None else None


def partition_matches(groups: list[CleanupGroup], cancel: threading.Event | None, *,
                      previous: PathDecisions | None = None) -> CleanupScope | None:
    """Apply platform and managed-file boundaries on the worker, keeping the original analysis unchanged."""
    guard = Guard()
    scope = CleanupScope([], [], PathDecisions(guard, {}))
    prior = previous.held if previous and guard.equivalent(previous.guard) else {}
    for group in groups:
        kept, held = [], []
        for i, node in enumerate(group.nodes):
            if i % PACE_EVERY == 0:
                give_way()
                if stopped(cancel):
                    return None
            path = node.path
            protected = prior.get(path)
            if protected is None:
                protected = guard.refuses(path) or private_path(path)
            if path and len(scope.decisions.held) < _LIMIT:
                scope.decisions.held[path] = protected
            (held if protected else kept).append(node)
        if not held:
            scope.candidates.append(group)
            continue
        if kept:
            scope.candidates.append(replace(group, nodes=kept, size=sum(node.size for node in kept)))
        details = replace(group.details, risk=CleanupRisk.PROTECTED)
        scope.protected.append(replace(group, nodes=held, size=sum(node.size for node in held), details=details))
    for matches in (scope.candidates, scope.protected):
        matches.sort(key=lambda g: (-g.size, g.key))
    return scope
