"""Measure net growth of named folder scopes independently of filtered or truncated change lists."""

from __future__ import annotations

import ntpath
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from je_file_tree.core.compare import SavedScan, _check, child_key, folder_key
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way, paced_entries

_Request = tuple[int, Iterator[str]]


@dataclass(frozen=True, slots=True)
class GrowthRule:
    """Limit the increase in logical bytes at a relative folder path, or the whole scan for an empty path."""

    path: str
    limit: int
    # The editor uses the original line even after normalising a path or swapping the two scans.
    line: int | None = field(default=None, kw_only=True, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.line is not None and (type(self.line) is not int or self.line < 1):
            raise ValueError("Expected a positive line number")
        if type(self.limit) is not int or self.limit < 0:
            raise ValueError("Expected a non-negative growth limit in whole bytes")
        if not isinstance(self.path, str):
            raise ValueError("Expected a relative folder path")
        if self.path:
            path = self.path.replace("\\", "/").removeprefix("./").rstrip("/")
            if (ntpath.splitdrive(path)[0] or "\0" in path or
                    any(part in ("", ".", "..") for part in path.split("/"))):
                raise ValueError("Expected a relative folder path below the scan root")
            object.__setattr__(self, "path", path)


@dataclass(frozen=True, slots=True)
class GrowthCheck:
    """A known addition, removal or size change, or an explicit reason the growth cannot be measured."""

    path: str
    limit: int
    before_bytes: int | None
    after_bytes: int | None
    change: int | None
    over_by: int | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class GrowthSummary:
    """Path-free counts and the largest measured excess, in bytes."""

    checked: int
    exceeded: int
    unknown: int
    max_over_by: int | None

    @property
    def within(self) -> int:
        """Count only limits that could be verified and were not exceeded."""
        return self.checked - self.exceeded - self.unknown


def summarize_growth(checks: Sequence[GrowthCheck], *, cancel: threading.Event | None = None) -> GrowthSummary:
    """Use one accounting rule for the editor, the offline report and the CI summary."""
    exceeded = unknown = 0
    maximum = None
    for check in paced_entries(checks, cancel):
        if check.reason or check.over_by is None:
            unknown += 1
        else:
            if check.over_by:
                exceeded += 1
            if maximum is None or check.over_by > maximum:
                maximum = check.over_by
    _check(cancel)
    return GrowthSummary(len(checks), exceeded, unknown, maximum)


@dataclass(frozen=True, slots=True)
class _Value:
    size: int | None = None
    reason: str | None = None


def _saved(scan: SavedScan, key: str) -> _Value:
    if key and scan.max_depth is not None and key.count("/") + 1 > scan.max_depth:
        return _Value(reason="depth_limit")
    if not scan.knows(key):
        return _Value(reason="incomplete")
    folder = scan.folders.get(key)
    return _Value(folder.size if folder is not None else None)


def _next_level(node: Node, pending: list[_Request], values: list[_Value], coverage: Coverage,
                cancel: threading.Event | None) -> dict[str, list[_Request]]:
    """Group the remaining rules by one component, keeping known descendants of partial folders usable."""
    blocked = None
    if node.is_link:
        blocked = "linked"
    elif not node.is_dir:
        blocked = "incomplete" if node.error is not None else "not_folder"
    branches: dict[str, list[_Request]] = {}
    for position, parts in paced_entries(pending, cancel):
        part = next(parts, None)
        if blocked:
            values[position] = _Value(reason=blocked)
        elif part is None:
            values[position] = _Value(reason="incomplete") if node in coverage.unsafe else _Value(node.size)
        else:
            branches.setdefault(part, []).append((position, parts))
    return branches


def _live(root: Node, keys: list[str], coverage: Coverage, cancel: threading.Event | None) -> list[_Value]:
    """Visit each named branch once. Keep one iterator per rule without storing every path prefix."""
    values = [_Value()] * len(keys)
    requests = [(i, iter(key.split("/") if key else ())) for i, key in enumerate(paced_entries(keys, cancel))]
    stack = [(root, requests)]
    while stack:
        _check(cancel)
        give_way()
        folder, pending = stack.pop()
        branches = _next_level(folder, pending, values, coverage, cancel)
        if not branches:
            continue
        for child in paced_entries(folder.children, cancel):
            if matches := branches.pop(child_key("", child.name), None):
                stack.append((child, matches))
                if not branches:
                    break
        if folder.error is not None:
            for unresolved in branches.values():
                for position, _parts in unresolved:
                    _check(cancel)
                    values[position] = _Value(reason="incomplete")
    _check(cancel)
    return values


def _check_growth(rule: GrowthRule, before: _Value, after: _Value) -> GrowthCheck:
    reason = None
    if before.reason:
        reason = "before_" + before.reason
    elif after.reason:
        reason = "after_" + after.reason
    elif before.size is None and after.size is None:
        reason = "missing"
    change = None if reason else (after.size or 0) - (before.size or 0)
    excess = None if change is None else max(0, change - rule.limit)
    return GrowthCheck(rule.path, rule.limit, before.size, after.size, change, excess, reason)


def _rule_keys(rules: Sequence[GrowthRule], combined: bool, cancel: threading.Event | None) -> list[str]:
    keys = []
    seen: set[str] = set()
    for rule in paced_entries(rules, cancel):
        if combined and rule.path:
            raise ValueError("Relative growth limits require single-folder scans")
        key = folder_key(rule.path)
        if key in seen:
            raise ValueError("Each folder may have only one growth limit")
        seen.add(key)
        keys.append(key)
    _check(cancel)
    return keys


def check_growth(before: SavedScan, after: SavedScan | Node, rules: Sequence[GrowthRule], *,
                 coverage: Coverage | None = None, interrupted: bool = False,
                 cancel: threading.Event | None = None) -> tuple[GrowthCheck, ...]:
    """Check whole-scope logical growth using the recorded depth, independent of preview options.

    A path present on one fully covered side alone is an addition or removal. Two missing sides
    cannot verify that the intended output folder was measured. Combined scans have no relative
    source namespace, so they support only a whole-scan rule.
    """
    _check(cancel)
    before.check_scope(combined=after.root is None if isinstance(after, SavedScan) else after.path is None)
    if not rules:
        return ()
    keys = _rule_keys(rules, before.root is None, cancel)
    later: list[_Value] = []
    if not isinstance(after, SavedScan) and interrupted:
        later = [_Value(reason="interrupted")] * len(keys)
    elif not isinstance(after, SavedScan):
        coverage = coverage if coverage is not None else coverage_of(after, cancel=cancel)
        if coverage is None:
            _check(cancel)
            raise ValueError("Missing coverage for the current scan")
        later = _live(after, keys, coverage, cancel)
    checks = []
    for index, rule in enumerate(paced_entries(rules, cancel)):
        key = keys[index]
        current = _saved(after, key) if isinstance(after, SavedScan) else later[index]
        checks.append(_check_growth(rule, _saved(before, key), current))
    _check(cancel)
    return tuple(checks)
