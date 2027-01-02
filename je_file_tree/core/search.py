"""Find entries anywhere in a scanned tree: by name, and by size, age, type and kind."""

from __future__ import annotations

import heapq
import math
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace

from je_file_tree.core.analysis import category_of, extension_of
from je_file_tree.core.name_regex import name_regex
from je_file_tree.core.node import Node
from je_file_tree.core.owner_id import OwnerID, owner_identifier, owner_name
from je_file_tree.core.pacing import give_way
from je_file_tree.core.search_terms import Observations, compile_terms, name_matcher

ANY, FILES, FOLDERS = "any", "files", "folders"
KINDS = (ANY, FILES, FOLDERS)
_CHECK_INTERVAL = 256


@dataclass(frozen=True, slots=True)
class Query:
    """What to look for; every condition given must hold.

    ``text`` is read by ``name_matcher``. Sizes are in bytes. ``changed_within`` and ``unchanged_for``
    are spans in seconds counted back from the moment of the search, so a saved query stays meaningful.
    ``category`` (a key of ``analysis.CATEGORIES``) matches files of that type only; ``kind`` is one of
    ``KINDS``. ``modified_since`` is an inclusive POSIX timestamp; ``modified_before``
    is exclusive. Unknown or nonfinite modification times fail any active time condition.

    With ``regex``, ``text`` is a regular expression found anywhere in a name (``name_regex``). ``exclude``
    is read like ``text``: a matching entry is left out, a matching folder with everything in it. ``owner``
    is part of a recorded owner's name or identifier. Depths count from the searched folder, whose own
    entries are at depth 1; deeper folders than ``max_depth`` are not looked into.
    """

    text: str = ""
    min_size: int | None = None
    max_size: int | None = None
    changed_within: float | None = None
    unchanged_for: float | None = None
    category: str | None = None
    kind: str = ANY
    modified_since: float | None = None
    modified_before: float | None = None
    regex: bool = False
    exclude: str = ""
    owner: str = ""
    min_depth: int | None = None
    max_depth: int | None = None
    observations: Observations = field(default_factory=Observations, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class MatchRows:
    """All matched nodes in traversal order, with one byte per row for summary accounting."""

    nodes: list[Node]
    included: bytearray

    @classmethod
    def from_files(cls, files: list[Node]) -> MatchRows:
        """Count each file once when no matching folder contributes its size."""
        return cls(files, bytearray(b"\1") * len(files))


@dataclass(frozen=True, slots=True)
class SearchResult:
    """What a search found: the ``limit`` largest matches, and the count and size of all of them.

    ``size`` counts an entry inside a matching folder once (with the folder).
    """

    matches: list[Node]
    count: int
    size: int
    rows: MatchRows | None = field(default=None, repr=False, compare=False)


def _batches(nodes: Sequence[Node], cancel: threading.Event) -> Iterator[Node]:
    for offset in range(0, len(nodes), _CHECK_INTERVAL):
        if cancel.is_set():
            return
        yield from nodes[offset:offset + _CHECK_INTERVAL]


def _interruptible(nodes: Sequence[Node], cancel: threading.Event | None) -> Iterable[Node]:
    return nodes if cancel is None or len(nodes) <= _CHECK_INTERVAL else _batches(nodes, cancel)


@dataclass(slots=True)
class _Totals:
    included: bytearray | None
    count: int = 0
    size: int = 0


def search(root: Node, query: Query | str, limit: int = 1000,
           cancel: threading.Event | None = None, *, now: float | None = None,
           capture: bool = False) -> SearchResult | None:
    """Every entry beneath ``root`` (files and folders, not ``root`` itself) that ``query`` accepts.

    A plain string is a name query. The matches are listed largest first; a query with no condition
    finds nothing. Checks cancellation between folders and within wide listings and rankings.
    Returns None on cancellation. ``now`` (a POSIX time) is what the age conditions count back from.
    With capture enabled, retain traversal rows and their contributions for full CSV export.
    With a zero limit and no capture, count matches without keeping or ranking them.
    """
    included = bytearray() if capture else None
    totals = _Totals(included)
    query = Query(text=query) if isinstance(query, str) else query
    matches = _matches(root, query, cancel, now, totals)
    rows = None
    if included is not None:
        rows = MatchRows(list(matches), included)
        if cancel is not None and cancel.is_set():
            return None
        matches = iter(_interruptible(rows.nodes, cancel))
    if limit > 0:
        # With no CSV capture, ranking 350,000 matches used 126 KB instead of 3.05 MB (Windows).
        largest = heapq.nlargest(limit, matches, key=_size)
    else:
        largest = []
        if rows is None:
            for _ in matches:  # Finish counting without keeping the matching nodes.
                pass
    if cancel is not None and cancel.is_set():
        return None
    return SearchResult(largest, totals.count, totals.size, rows)


@dataclass(frozen=True, slots=True)
class _Bounds:
    """Which part of the tree a search looks at."""

    excluded: Callable[[str], object] | None = None
    min_depth: int | None = None
    max_depth: int | None = None

    def stops(self, depth: int) -> bool:
        """Whether entries below ``depth`` are too deep."""
        return self.max_depth is not None and depth >= self.max_depth

    def deep_enough(self, depth: int) -> bool:
        """Whether entries at ``depth`` count."""
        return self.min_depth is None or depth >= self.min_depth


def file_candidates(rows: Sequence[Node], cancel: threading.Event) -> Iterator[Node]:
    """Revisit captured search rows for a content check, even when one folder is very wide."""
    for node in _interruptible(rows, cancel):
        if not node.is_dir and not node.is_link:
            yield node


def file_result(files: list[Node], limit: int, cancel: threading.Event, *,
                within: Sequence[Node] | None = None) -> SearchResult | None:
    """Rank the already matched files and prepare every CSV row off the GUI thread.

    A fresh content check already has the files in traversal order. After a tree refresh, keep
    only the same nodes still present in the new traversal. A replacement at the same path has
    not had its contents checked. The caller owns the lists and must leave them unchanged.
    """
    if cancel.is_set():
        return None
    if within is not None and files:
        chosen = set(_interruptible(files, cancel))
        files = [node for node in _interruptible(within, cancel)
                 if node in chosen and not node.is_dir and not node.is_link]
        del chosen
    if cancel.is_set():
        return None
    total = sum(node.size for node in _interruptible(files, cancel))
    largest = heapq.nlargest(limit, _interruptible(files, cancel), key=_size)
    if cancel.is_set():
        return None
    return SearchResult(largest, len(files), total, MatchRows.from_files(files))


def matching_files(root: Node, query: Query, *, cancel: threading.Event | None = None,
                   now: float | None = None) -> Iterator[Node]:
    """Yield only file candidates for content search, in traversal order with all query bounds.

    Callers must discard the result if cancellation is set. Each file still needs identity checks
    before its contents can be read.
    """
    for child in _matches(root, query, cancel, now, None):
        if not child.is_dir and not child.is_link:
            yield child


def _matches(root: Node, query: Query, cancel: threading.Event | None,
             now: float | None, totals: _Totals | None) -> Iterator[Node]:
    """Yield matches and optionally accumulate sizes outside matched ancestors.

    Determine that on the way down. Walking every match's parents took 3.6 s of a 6.9 s
    profiled search of 1,000,000 files (2026-11-14).
    """
    by_name = ":" not in query.text and query == Query(text=query.text)
    test = name_matcher(query.text) if by_name else accepts(query, time.time() if now is None else now, cancel=cancel)
    if test is None:
        return
    count = size = 0
    bounds = _Bounds() if by_name else _Bounds(name_matcher(query.exclude), query.min_depth, query.max_depth)
    excluded = bounds.excluded
    sources = root.children if root.path is None else (root,)
    stack = [(source, False, 0) for source in sources]
    while stack:
        if cancel is not None and cancel.is_set():
            return
        give_way()
        folder, counted, above = stack.pop()
        depth = above + 1
        if bounds.stops(above):
            continue
        counts = bounds.deep_enough(depth)
        for child in _interruptible(folder.children, cancel):
            if excluded is not None and excluded(child.name) is not None:
                continue
            matched = counts and bool(test(child.name if by_name else child))
            if matched:
                if totals is not None:
                    count += 1
                    if not counted:
                        size += child.size
                    if totals.included is not None:
                        totals.included.append(not counted)
                yield child
            if child.children:
                stack.append((child, counted or matched, depth))
    if totals is not None:
        totals.count, totals.size = count, size


def accepts(query: Query, now: float, *, cancel: threading.Event | None = None) -> Callable[[Node], bool] | None:
    """The test of an entry against every condition of ``query``; None when it has no condition at all."""
    fields = []
    if not query.regex and ":" in query.text:
        text, fields = compile_terms(query.text, now, query.observations, cancel)
        query = replace(query, text=text)
    name = _name_test(query)
    kind = _kind_test(query)
    kept = _kept_by_size_and_age(query, now)
    owned = _owner_test(query.owner)
    if (not fields and name is None and kind is None and kept is None and owned is None
            and name_matcher(query.exclude) is None and query.min_depth is None and query.max_depth is None):
        return None

    def test(node: Node) -> bool:
        if owned is not None and not owned(node):
            return False
        if name is not None and name(node.name) is None:
            return False
        if kind is not None and not kind(node):
            return False
        if kept is not None and not kept(node):
            return False
        return not fields or all(condition(node) for condition in fields)

    return test


def _name_test(query: Query) -> Callable[[str], object] | None:
    """The test of a name; None when the query names nothing."""
    if query.regex and query.text:
        return name_regex(query.text).search
    return name_matcher(query.text)


def _owner_test(text: str) -> Callable[[Node], bool] | None:
    """One test for a recorded owner; each owner's name is looked up once, entries without one never match."""
    wanted = text.strip().casefold()
    if not wanted:
        return None
    answers: dict[OwnerID, bool] = {}

    def test(node: Node) -> bool:
        owner = node.owner
        if owner is None or node.is_dir:
            return False
        if owner not in answers:
            answers[owner] = (wanted in owner_identifier(owner).casefold()
                              or wanted in owner_name(owner).casefold())
        return answers[owner]

    return test


def _kind_test(query: Query) -> Callable[[Node], bool] | None:
    """One test for the kind and the file type of ``query`` (None when it asks for neither)."""
    category = query.category
    if category is not None:
        if query.kind == FOLDERS:
            return lambda node: False  # a file type with folders only: every condition must hold, none can
        return lambda node: not node.is_dir and category_of(extension_of(node.name)) == category
    if query.kind == FILES:
        return lambda node: not node.is_dir
    if query.kind == FOLDERS:
        return lambda node: node.is_dir and not node.is_link
    return None


def _kept_by_size_and_age(query: Query, now: float) -> Callable[[Node], bool] | None:
    """One test for the size and age conditions of ``query`` (None when it has none)."""
    least = query.min_size if query.min_size is not None else -1
    most = query.max_size if query.max_size is not None else float("inf")
    since = now - query.changed_within if query.changed_within is not None else float("-inf")
    before = now - query.unchanged_for if query.unchanged_for is not None else None
    time_active = any(value is not None for value in (
        query.changed_within, query.unchanged_for, query.modified_since, query.modified_before))
    if query.min_size is None and query.max_size is None and not time_active:
        return None
    since = max(since, query.modified_since if query.modified_since is not None else float("-inf"))
    until = query.modified_before if query.modified_before is not None else float("inf")

    def kept(node: Node) -> bool:
        if not least <= node.size <= most:
            return False
        if not time_active:
            return True
        modified = node.modified
        return (math.isfinite(modified) and modified > 0 and since <= modified < until
                and (before is None or modified <= before))

    return kept



def _size(node: Node) -> int:
    return node.size
