"""Typed inline search predicates over the scan and its published observations only."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property
import math
import operator
import re
import threading
from typing import TYPE_CHECKING, TypeVar

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.problem_files import WINDOWS_PATH_LIMIT
from je_file_tree.core.size_input import parse_bytes

if TYPE_CHECKING:
    from je_file_tree.core.cleanup import CleanupGroup, RuleDetails
    from je_file_tree.core.duplicates import DuplicateGroup
    from je_file_tree.core.media_distribution import MediaFile

# Remove the separator after each predicate, keeping literal spaces between ordinary words.
_TERM = re.compile(r"(?<!\S)(size|ext|modified|width|duration|duplicate|cleanup|cache|empty|longpath):(\S*)\s*", re.I)
_NUMBER = re.compile(r"(>=|<=|>|<|=)?([0-9]{1,18}(?:\.[0-9]{1,9})?)([a-z]*)")
_SIZE = {suffix: 1024 ** power for power, prefix in enumerate(("", "k", "m", "g", "t", "p"))
         for suffix in (prefix + "b", prefix + "ib") if suffix != "ib"}
_TIMES = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_COMPARE = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "=": operator.eq}
_LIMIT = 32
_PACE = 4096
Test = Callable[[Node], bool]
T = TypeVar("T")


class TermError(ValueError):
    """A recognized field cannot be silently reinterpreted as an unrestricted search."""


@dataclass(frozen=True, slots=True)
class Observations:
    """Capture existing groups by reference. Search keys use node identity, never a pathname."""

    media: Sequence[MediaFile] | None = None
    cleanup: Sequence[CleanupGroup] | None = None
    duplicates: Sequence[DuplicateGroup] | None = None


def dependencies(text: str) -> set[str]:
    """Identify the existing analyses that should re-run the current search when they finish."""
    fields = {match[1].lower() for match in _TERM.finditer(text)}
    return {source for source, keys in (("media", {"width", "duration"}), ("cleanup", {"cache", "cleanup"}),
                                        ("duplicates", {"duplicate"})) if fields & keys}


class _Indexes:
    """Build just the requested indexes in the search worker. Validation builds none."""

    def __init__(self, data: Observations, cancel: threading.Event | None):
        self.data, self.cancel = data, cancel

    def _rows(self, rows: Iterable[T]) -> Iterable[T]:
        for i, row in enumerate(rows):
            if i % _PACE == 0:
                if self.cancel is not None and self.cancel.is_set():
                    return
                give_way()
            yield row

    @cached_property
    def media(self) -> dict[Node, MediaFile]:
        return {row.node: row for row in self._rows(self.data.media or ()) if row.included}

    @cached_property
    def cleanup(self) -> dict[Node, RuleDetails]:
        pairs = ((node, group.details) for group in self.data.cleanup or () for node in group.nodes)
        return dict(self._rows(pairs))

    @cached_property
    def duplicates(self) -> set[Node]:
        return set(self._rows(node for group in self.data.duplicates or () for node in group.files))


def _numeric(field: str, value: str, now: float, index: _Indexes) -> Test:
    match = _NUMBER.fullmatch(value)
    if not match:
        raise TermError(field)
    op, number, unit = match.groups()
    compare = _COMPARE[op or ("<=" if field == "modified" else "=")]
    if field == "size":
        try:
            bound = parse_bytes(number, _SIZE[unit or "b"])
        except (ValueError, KeyError) as exc:
            raise TermError(field) from exc
        return lambda node: compare(node.size, bound)
    if field == "width":
        if unit not in ("px", "") or "." in number:
            raise TermError(field)
        pixels = int(number)
        return lambda node: bool((row := index.media.get(node)) and row.resolution
                                 and compare(row.resolution[0], pixels))
    if unit not in _TIMES:
        raise TermError(field)
    seconds = float(number) * _TIMES[unit]
    if field == "duration":
        return lambda node: bool((row := index.media.get(node)) and 0 < row.duration < math.inf
                                 and compare(row.duration, seconds))
    return lambda node: 0 < node.modified <= now and compare(now - node.modified, seconds)


def _predicate(field: str, value: str, now: float, index: _Indexes) -> Test:
    if field == "ext":
        extensions = frozenset("." + part.removeprefix(".") for part in value.split(","))
        if "." in extensions or any(char in value for char in "*/\\:;"):
            raise TermError(field)
        return lambda node: not node.is_dir and extension_of(node.name) in extensions
    if field in ("size", "width", "duration", "modified"):
        return _numeric(field, value, now, index)
    if field == "cleanup":
        if value not in ("low", "manual", "review", "protected", "all"):
            raise TermError(field)
        return lambda node: bool((details := index.cleanup.get(node)) and (value in ("all", details.risk)))
    return _flag(field, value, index)


def _flag(field: str, value: str, index: _Indexes) -> Test:
    if value != "true":
        raise TermError(field)
    if field == "duplicate":
        return lambda node: node in index.duplicates
    if field == "cache":
        return lambda node: bool((details := index.cleanup.get(node)) and details.category == "cache")
    if field == "empty":
        return lambda node: node.is_dir and not (node.is_link or node.error or node.children)
    return lambda node: len((node.path or "").encode("utf-16-le", "surrogatepass")) // 2 >= WINDOWS_PATH_LIMIT


def compile_terms(text: str, now: float, data: Observations, cancel: threading.Event | None) -> tuple[str, list[Test]]:
    """Keep ordinary words together and combine all recognized fields with logical AND."""
    tests = []
    index = _Indexes(data, cancel)

    def remove(match: re.Match[str]) -> str:
        if len(tests) >= _LIMIT:
            raise TermError("limit")
        tests.append(_predicate(match[1].lower(), match[2].lower(), now, index))
        return ""

    return _TERM.sub(remove, text).strip(), tests
