"""Split the current scan's matches into reviewable candidates and protected reference rows."""

from __future__ import annotations

from dataclasses import dataclass, replace
import threading

from je_file_tree.core.cleanup import CleanupGroup, CleanupRisk, private_path
from je_file_tree.core.custom_rules import Guard
from je_file_tree.core.node import PACE_EVERY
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


def partition_matches(groups: list[CleanupGroup], cancel: threading.Event, *,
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
