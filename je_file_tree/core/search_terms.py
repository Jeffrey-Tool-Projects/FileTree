"""Typed inline search predicates over the scan and its published observations only."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
import fnmatch
from functools import cached_property
import math
import operator
import re
import threading
import unicodedata
from typing import TYPE_CHECKING, TypeVar

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.problem_files import WINDOWS_PATH_LIMIT
from je_file_tree.core.scan_paths import windows_length
from je_file_tree.core.search_logic import Expression, MAX_TERMS, TermError, Test, is_expression, tokens
from je_file_tree.core.size_input import parse_bytes

if TYPE_CHECKING:
    from je_file_tree.core.cleanup import CleanupGroup, RuleDetails
    from je_file_tree.core.duplicates import DuplicateGroup
    from je_file_tree.core.media_distribution import MediaFile

# Remove the separator after each predicate, keeping literal spaces between ordinary words.
_TERM = re.compile(r"(?<!\S)(size|alloc|ext|modified|width|duration|duplicate|cleanup|cache|empty|longpath"
                   r"|namelen|pathlen):(\S*)\s*", re.I)
_NUMBER = re.compile(r"(>=|<=|>|<|=)?([0-9]{1,18}(?:\.[0-9]{1,9})?)([a-z]*)")
_SIZE = {suffix: 1024 ** power for power, prefix in enumerate(("", "k", "m", "g", "t", "p"))
         for suffix in (prefix + "b", prefix + "ib") if suffix != "ib"}
_TIMES = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_COMPARE = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "=": operator.eq}
WILDCARDS = frozenset("*?[")
_LATIN_MARK, _LAST_MARK = "\u0300", "\u036f"
# Letters that can carry a Latin accent (Latin-1 Supplement, Latin Extended-A/B and Additional) or the marks.
_ACCENTED = re.compile("[\u00c0-\u024f\u0300-\u036f\u1e00-\u1eff]")
_DATE = re.compile(r"(>=|<=|>|<|=)?([0-9]{4}-[0-9]{2}-[0-9]{2})")
_PACE = 4096
T = TypeVar("T")


def name_matcher(query: str) -> Callable[[str], object] | None:
    """A test for names (truthy when one matches), from what the user typed; None when there is nothing to look for.

    Case and Latin accents never matter (``fold_accents``). Several patterns are separated by ``;``.
    A pattern with ``*``, ``?`` or ``[...]`` must match the whole name (``*.mp4``); plain text matches
    anywhere in it (``backup``).
    """
    parts = [fold_accents(part.strip()) for part in query.split(";") if part.strip()]
    if not parts:
        return None
    expressions = [fnmatch.translate(part) if WILDCARDS & set(part) else rf"(?s:.*{re.escape(part)}.*)\Z"
                   for part in parts]
    match = re.compile("|".join(f"(?:{expression})" for expression in expressions), re.IGNORECASE).match
    return lambda name: match(name if name.isascii() else fold_accents(name))


def fold_accents(text: str) -> str:
    """``text`` without Latin accents ("mêlée" → "melee"), as WizTree's accent-insensitive search.

    Only the Combining Diacritical Marks block (U+0300–U+036F) is dropped after canonical decomposition,
    so Japanese voiced marks (が is not か) and every other script keep their meaning. ASCII text, the
    common case, is returned at once without decomposing, and so is text with no letter that can carry
    an accent. Measured 2026-12-18: matching 300,000 names (a third accented, a third Chinese) took 0.22 s.
    """
    if text.isascii() or _ACCENTED.search(text) is None:  # CJK and the like: nothing to fold, no decomposing
        return text
    decomposed = unicodedata.normalize("NFD", text)
    return unicodedata.normalize("NFC", "".join(char for char in decomposed if not _LATIN_MARK <= char <= _LAST_MARK))


@dataclass(frozen=True, slots=True)
class Observations:
    """Capture existing groups by reference. Search keys use node identity, never a pathname."""

    media: Sequence[MediaFile] | None = None
    cleanup: Sequence[CleanupGroup] | None = None
    duplicates: Sequence[DuplicateGroup] | None = None


def as_expression(text: str) -> str:
    """Preserve the meaning of legacy free text when appending an explicit Boolean clause."""
    text = text.strip()
    if not text or is_expression(text):
        return text
    name = _TERM.sub("", text).strip()
    fields = [m[0].strip() for m in _TERM.finditer(text)]
    if name:
        name = name.replace('"', '""')
        fields.insert(0, f'name:"{name}"')
    return " AND ".join(fields)


def dependencies(text: str) -> set[str]:
    """Identify the existing analyses that should re-run the current search when they finish."""
    if is_expression(text):
        try:
            fields = {field for field, _ in tokens(text)}
        except TermError:
            return set()
    else:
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


def _calendar(match: re.Match[str]) -> Test:
    op, text = match.groups()
    try:
        day = datetime.fromisoformat(text)
        start, end = day.timestamp(), (day + timedelta(days=1)).timestamp()
    except (OSError, ValueError, OverflowError) as error:
        raise TermError("modified") from error
    if op in (None, "="):
        return lambda node: start <= node.modified < end
    if op in (">", ">="):
        return lambda node: node.modified >= (end if op == ">" else start)
    return lambda node: node.modified < (end if op == "<=" else start)


def _numeric(field: str, value: str, now: float, index: _Indexes) -> Test:
    match = _NUMBER.fullmatch(value)
    if not match:
        raise TermError(field)
    op, number, unit = match.groups()
    compare = _COMPARE[op or ("<=" if field == "modified" else "=")]
    if field in ("size", "alloc"):
        try:
            bound = parse_bytes(number, _SIZE[unit or "b"])
        except (ValueError, KeyError) as exc:
            raise TermError(field) from exc
        if field == "alloc":  # space on disk, as WizTree's a>= filters: compressed, sparse, cloud-only files differ
            return lambda node: compare(node.allocated, bound)
        return lambda node: compare(node.size, bound)
    if field in ("namelen", "pathlen"):
        return _length(field, op, number, unit)
    if field == "width":
        if unit not in ("px", "") or "." in number:
            raise TermError(field)
        pixels = int(number)
        return lambda node: (compare(row.resolution[0], pixels)
                             if (row := index.media.get(node)) and row.resolution and row.resolution[0] > 0 else None)
    if unit not in _TIMES:
        raise TermError(field)
    seconds = float(number) * _TIMES[unit]
    if field == "duration":
        return lambda node: (compare(row.duration, seconds)
                             if (row := index.media.get(node)) and 0 < row.duration < math.inf else None)
    return lambda node: compare(now - node.modified, seconds) if 0 < node.modified <= now else None


def _length(field: str, op: str | None, number: str, unit: str) -> Test:
    """``namelen:``/``pathlen:``: characters in the name or the full path, as WizTree's namelen and pathlen."""
    if unit or "." in number:
        raise TermError(field)
    compare, length = _COMPARE[op or "="], int(number)
    if field == "namelen":
        return lambda node: compare(len(node.name), length)
    return lambda node: compare(len(node.path or ""), length)


def _predicate(field: str, value: str, now: float, index: _Indexes) -> Test:
    if field == "name":
        matcher = name_matcher(value)
        if matcher is None:
            raise TermError(field)
        return lambda node: matcher(node.name) is not None
    value = value.lower()
    if field == "modified" and (match := _DATE.fullmatch(value)):
        calendar = _calendar(match)
        return lambda node: calendar(node) if 0 < node.modified < math.inf else None
    if field == "ext":
        extensions = frozenset("." + part.removeprefix(".") for part in value.split(","))
        if "." in extensions or any(char in value for char in "*/\\:;"):
            raise TermError(field)
        return lambda node: not node.is_dir and extension_of(node.name) in extensions
    if field in ("size", "alloc", "width", "duration", "modified", "namelen", "pathlen"):
        return _numeric(field, value, now, index)
    if field == "cleanup":
        if value not in ("low", "manual", "review", "protected", "all"):
            raise TermError(field)
        return lambda node: (bool((details := index.cleanup.get(node)) and value in ("all", details.risk))
                             if index.data.cleanup is not None else None)
    return _flag(field, value, index)


def _flag(field: str, value: str, index: _Indexes) -> Test:
    if value != "true":
        raise TermError(field)
    if field == "duplicate":
        return lambda node: node in index.duplicates if index.data.duplicates is not None else None
    if field == "cache":
        return lambda node: (bool((details := index.cleanup.get(node)) and details.category == "cache")
                             if index.data.cleanup is not None else None)
    if field == "empty":
        return lambda node: node.is_dir and not (node.is_link or node.error or node.children)
    return lambda node: windows_length(node.path or "") >= WINDOWS_PATH_LIMIT


def compile_terms(text: str, now: float, data: Observations, cancel: threading.Event | None) -> tuple[str, list[Test]]:
    """Compile explicit Boolean filters or combine legacy fields with a literal name."""
    tests = []
    index = _Indexes(data, cancel)
    if is_expression(text):
        expression = Expression(text, lambda field, value: _predicate(field, value, now, index))
        return "", [expression.compile()]

    def remove(match: re.Match[str]) -> str:
        if len(tests) >= MAX_TERMS:
            raise TermError("limit")
        tests.append(_predicate(match[1].lower(), match[2].lower(), now, index))
        return ""

    return _TERM.sub(remove, text).strip(), tests
