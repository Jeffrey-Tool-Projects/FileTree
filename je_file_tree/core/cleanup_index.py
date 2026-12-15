"""Reusable, single-generation metadata for smart cleanup over in-place directory reads."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
import threading
import fnmatch
from pathlib import Path
import re
from typing import TYPE_CHECKING

from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way, stopped

if TYPE_CHECKING:
    from je_file_tree.core.cleanup import Rule
    from je_file_tree.core.cleanup_policy import CleanupPolicy


@dataclass(frozen=True, slots=True)
class Decision:
    """Direct matches and children the matcher descended into, before inactivity filtering."""

    matches: dict[str, list[Node]]
    deeper: tuple[Node, ...]
    children: Sequence[Node]

    def files(self) -> dict[str, tuple[Node, str | None]]:
        """Previous matching and nonmatching names. Each refilled file still needs a snapshot check."""
        keys = {node: key for key, nodes in self.matches.items() for node in nodes if not node.is_dir}
        return {node.name: (node, keys.get(node)) for node in self.children
                if not node.is_dir and not node.is_link and not node.error and node.snapshot}


@dataclass(frozen=True, slots=True)
class Listing:
    """All directories plus exceptional entries relevant to coverage, exclusions or Git ancestry."""

    modified: float
    git: bool
    entries: tuple[Node, ...]
    excluded: tuple[Node, ...]

    @classmethod
    def inspect(cls, folder: Node, policy: CleanupPolicy | None, cancel: threading.Event) -> Listing | None:
        """Only this path needs to examine ordinary files in a directory."""
        entries = []
        excluded = []
        git = False
        for count, child in enumerate(folder.children):
            if count and count % PACE_EVERY == 0:
                give_way()
                if stopped(cancel):
                    return None
            if (child.name.startswith(".") and child.name.casefold() in (".git", ".gitmodules")
                    and child.error is None and not child.is_link):
                git = True
            if child.is_dir or child.error is not None:
                entries.append(child)
            if policy is not None and policy.exclusions and policy.excludes(child):
                excluded.append(child)
        return cls(folder.modified, git, tuple(entries), tuple(excluded))


@dataclass(slots=True)
class RuleImpact:
    """Conservative name filters for built-in rule toggles and age changes.

    Always check every rule when reclassifying a matching directory to preserve
    precedence. Exclusion and custom rule edits require a fresh survey.
    """

    folders: set[str] = field(default_factory=set)
    temporary: set[str] = field(default_factory=set)
    files: list[tuple[str | None, re.Pattern[str]]] = field(default_factory=list)
    worktrees: bool = False

    def include(self, rule: Rule) -> None:
        """Match the same case and wildcard conventions as the full matcher."""
        leaves = {name.rstrip("/").rsplit("/", 1)[-1].casefold() for name in rule.folders}
        self.folders.update(leaves)
        if rule.key == "temp":
            self.temporary.update(leaves)
        elif rule.key == "stale_worktrees":
            self.worktrees = True
        if rule.files:
            scope = rule.in_folder.casefold() if rule.in_folder else None
            names = "|".join(fnmatch.translate(name) for name in rule.files)
            self.files.append((scope, re.compile(names, re.IGNORECASE)))

    def affects(self, folder: Node, row: Listing, cancel: threading.Event) -> bool:
        """Allow false positives for ambiguous sibling/project evidence, never false negatives."""
        if self.worktrees and row.git:
            return True
        if self.folders and any(fnmatch.fnmatchcase(child.name.casefold(), pattern)
                                for child in row.entries if child.is_dir for pattern in self.folders):
            return True
        if not self.temporary and not self.files:
            return False
        leaf = (folder.name if folder.parent and folder.parent.name else Path(folder.name).name).casefold()
        if any(fnmatch.fnmatchcase(leaf, pattern) for pattern in self.temporary):
            return True
        return self._matches_files(folder, leaf, cancel)

    def _matches_files(self, folder: Node, leaf: str, cancel: threading.Event) -> bool:
        for scope, pattern in self.files:
            if scope is not None and leaf != scope:
                continue
            for count, node in enumerate(folder.children):
                if count and count % PACE_EVERY == 0:
                    give_way()
                    if stopped(cancel):
                        return True
                if not node.is_dir and pattern.match(node.name):
                    return True
        return False


@dataclass(slots=True)
class CleanupIndex:
    """Built privately by a single worker and never mutated after publication."""

    listings: dict[Node, Listing] = field(default_factory=dict)
    decisions: dict[Node, Decision] = field(default_factory=dict)
    refresh: dict[Node, Decision] = field(default_factory=dict)
    inactive: dict[Node, str] = field(default_factory=dict)
    reused: int = 0

    def entries(self, node: Node) -> Sequence[Node]:
        """Include directory links and failed files in the coverage survey."""
        return self.listings[node].entries

    def exclusions(self, root: Node, policy: CleanupPolicy) -> set[Node]:
        """Parents precede descendants. Never collapse an excluded path into its ancestor."""
        omitted = {root} if policy.excludes(root) else set()
        for folder, row in self.listings.items():
            if folder.parent in omitted:
                omitted.add(folder)
            omitted.update(row.excluded)
        return omitted


def _changed(root: Node, changed: tuple[Node, ...]) -> set[Node]:
    dirty: set[Node] = set()
    for folder in changed:
        current = folder
        while current not in dirty:
            dirty.add(current)
            if current is root or current.parent is None:
                break
            current = current.parent
        # A new, removed or replaced project marker affects the dependent sibling.
        dirty.update(child for child in folder.children
                     if child.is_dir and child.name.casefold() in ("library", ".godot"))
        # A Unity version file supplies evidence for a sibling Library/ShaderCache.
        if folder.name.casefold() == "projectsettings" and folder.parent is not None:
            dirty.update(child for child in folder.parent.children
                         if child.is_dir and child.name.casefold() == "library")
    return dirty


def build_index(root: Node, policy: CleanupPolicy | None, cancel: threading.Event, *,
                previous: CleanupIndex | None, changed: tuple[Node, ...], impact: RuleImpact | None = None,
                progress: Callable[[int], None] | None = None) -> CleanupIndex | None:
    """Rebuild structural data at refills and reclassify their ancestors.

    A changed Git ancestor invalidates its entire subtree. Other changes only
    invalidate directly read folders, their ancestors and project dependencies.
    """
    index = CleanupIndex()
    dirty = _changed(root, changed)
    refilled = set(changed)
    stack = [(root, False)]
    while stack:
        give_way()
        if stopped(cancel):
            return None
        folder, git_changed = stack.pop()
        old = previous.listings.get(folder) if previous is not None else None
        decision = previous.decisions.get(folder) if previous is not None else None
        row = old
        if row is None or folder in refilled:
            row = Listing.inspect(folder, policy, cancel)
            if row is None:
                return None
            if old is not None and old.git != row.git:
                git_changed = True
        elif row.modified != folder.modified:
            row = Listing(folder.modified, row.git, row.entries, row.excluded)
        if (previous is not None and row is old and folder not in dirty and not git_changed
                and folder in previous.inactive):
            index.inactive[folder] = previous.inactive[folder]
        if decision is not None:
            if (not git_changed and folder not in dirty and row is old
                    and (impact is None or not impact.affects(folder, row, cancel))):
                index.decisions[folder] = decision
            elif decision.children is not folder.children:
                index.refresh[folder] = decision
        index.listings[folder] = row
        if progress is not None and len(index.listings) % PACE_EVERY == 0:
            progress(len(index.listings))
        stack.extend((child, git_changed) for child in row.entries if child.is_dir and not child.is_link)
    if progress is not None:
        progress(len(index.listings))
    return index
