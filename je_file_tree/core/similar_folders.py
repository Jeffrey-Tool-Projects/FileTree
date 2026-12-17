"""Bounded folder candidates by overlap of direct file names, without file reads."""

from __future__ import annotations

from collections import Counter, defaultdict
import threading

from je_file_tree.core.duplicate_folders import DuplicateFolderGroup
from je_file_tree.core.duplicates import DuplicateResult, DuplicateSearchCancelledError
from je_file_tree.core.duplicates_compare import ComparisonScope
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way

MAX_LOOKUPS = 2_000_000
_MAX_NAMES = 500_000
_MAX_PAIRS = 1000
_MIN_FILES = 2
_PERCENT = 80


def _names(folder: Node, cancel: threading.Event, budget: int) -> set[str] | None:
    names = set()
    for child in folder.children:
        if cancel.is_set():
            raise DuplicateSearchCancelledError
        if child.error or child.is_link:
            return None
        if not child.is_dir:
            names.add(child.name)
            if len(names) > max(budget, 1):
                break
    return names


def find_similar_folders(root: Node, scope: ComparisonScope, cancel: threading.Event) -> DuplicateResult:
    """Find pairs sharing at least 80% of their combined unique direct file names.

    Index only names, count one intersection per pair, and report partial coverage on
    high-frequency names instead of silently truncating a quadratic search.
    """
    owners = defaultdict(list)
    sizes = {}
    groups = []
    remaining = MAX_LOOKUPS
    budget = _MAX_NAMES
    for folder in root.iter_nodes():
        if cancel.is_set():
            raise DuplicateSearchCancelledError
        if not folder.is_dir or folder is root or folder.error or folder.is_link:
            continue
        give_way()
        names = _names(folder, cancel, budget)
        if not names or len(names) < _MIN_FILES:
            continue
        budget -= len(names)
        if budget < 0:
            return DuplicateResult([], 0, 0, 0, groups, folders_limited=True)
        intersections = Counter()
        for name in sorted(names):
            if cancel.is_set():
                raise DuplicateSearchCancelledError
            matches = owners[name]
            remaining -= len(matches)
            if remaining < 0:
                return DuplicateResult([], 0, 0, 0, groups, folders_limited=True)
            intersections.update(matches)
            matches.append(folder)
        sizes[folder] = len(names)
        for other, shared in intersections.items():
            if cancel.is_set():
                raise DuplicateSearchCancelledError
            total = sizes[other] + len(names) - shared
            if shared * 100 < _PERCENT * total or not scope.accepts([other, folder]):
                continue
            if len(groups) >= _MAX_PAIRS:
                return DuplicateResult([], 0, 0, 0, groups, folders_limited=True)
            groups.append(DuplicateFolderGroup([other, folder], 0, shared, overlap=(shared, total)))
    return DuplicateResult([], 0, 0, 0, groups)
