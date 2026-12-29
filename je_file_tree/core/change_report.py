"""Filter folder changes and rank the same matches for previews and full CSV reports."""

from __future__ import annotations

import heapq
import os
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import chain, islice, repeat

from je_file_tree.core import export
from je_file_tree.core.compare import FolderChange, _check, _size_change

CHANGE_KINDS = ("all", "growth", "shrink", "added", "removed")

# In five 120,000-folder exports, batches this size cut the median worst Qt timer gap
# from 370 to 33 ms. Merging took 0.9 s longer overall, so the CLI still uses a single sort.
_RUN_SIZE = 8192
_RunRow = tuple[str, int | None, int | None, FolderChange | None]


@dataclass(frozen=True, slots=True)
class ChangeFilter:
    """Select by signed direction or missing side, minimum absolute bytes and literal path text."""

    kind: str = "all"
    min_change: int = 0
    path_contains: str = ""

    def __post_init__(self) -> None:
        if self.kind not in CHANGE_KINDS:
            raise ValueError("unknown change kind")
        if type(self.min_change) is not int or self.min_change < 0:
            raise ValueError("expected a non-negative change in bytes")

    def matching(self, rows: Iterable[FolderChange], *,
                 cancel: threading.Event | None = None) -> Iterator[FolderChange]:
        """Yield matching changes in input order, raising ComparisonCancelledError on cancellation."""
        _check(cancel)
        needle = self.path_contains.casefold()
        if cancel is None and not needle and not self.min_change and self.kind == "all":
            yield from rows
            return
        for row in rows:
            _check(cancel)
            if self.min_change and abs(row.change) < self.min_change:
                continue
            if needle and needle not in row.path.casefold():
                continue
            if self.kind != "all" and not _matches_kind(row, self.kind):
                continue
            yield row
            _check(cancel)
        _check(cancel)


@dataclass(frozen=True, slots=True)
class ChangeReport:
    """The count of all matching changes and the largest ones in display order."""

    count: int
    rows: tuple[FolderChange, ...]


def _matches_kind(row: FolderChange, kind: str) -> bool:
    if kind == "growth":
        return row.change > 0
    if kind == "shrink":
        return row.change < 0
    if kind == "added":
        return row.before is None
    if kind == "removed":
        return row.after is None
    return True


def _magnitude_order(row: FolderChange | _RunRow) -> tuple[int, int, str, str]:
    if isinstance(row, tuple):
        path, before, after, _ = row
        change = _size_change(before, after)
    else:
        path, change = row.path, row.change
    return -abs(change), -change, path.lower(), path


def _columns(run: list[FolderChange], limit: int) -> Iterator[_RunRow]:
    """Only the first limit rows in a sorted run can enter the merged preview."""
    # At 32,769 matches and a 1,000-row preview, peak extra Python allocations fell from 3.99 to 3.02 MiB in five runs.
    head = run[:limit]
    del run[:limit]
    candidates = ((row.path, row.before, row.after, row) for row in head)
    remaining = zip([row.path for row in run], [row.before for row in run], [row.after for row in run],
                    repeat(None, len(run)), strict=True)
    return chain(candidates, remaining)


def _rank_runs(rows: Iterator[FolderChange], limit: int, cancel: threading.Event) -> Iterator[_RunRow]:
    """Finish reading before opening the CSV, then merge in source order for equal keys."""
    runs: list[Iterator[_RunRow]] = []
    while True:
        run = list(islice(rows, _RUN_SIZE))
        _check(cancel)
        if not run:
            return runs[0] if len(runs) == 1 else heapq.merge(*runs, key=_magnitude_order)
        run.sort(key=_magnitude_order)
        _check(cancel)
        runs.append(_columns(run, limit))
        del run


def _capture_preview(rows: Iterator[_RunRow], preview: list[FolderChange],
                     limit: int) -> Iterator[list[str | int | None]]:
    for path, before, after, candidate in rows:
        if candidate is not None and len(preview) < limit:
            preview.append(candidate)
        yield export._change_row(path, before, after, _size_change(before, after))


def collect_changes(rows: Iterable[FolderChange], *, limit: int, filters: ChangeFilter = ChangeFilter(),
                    csv: str | os.PathLike[str] | None = None, cancel: threading.Event | None = None) -> ChangeReport:
    """Rank every match and retain at most limit rows. Cancellation raises ComparisonCancelledError.

    With 100,000 changed folders and --limit 20, the heap reduced peak Python allocations for the preview
    from 24.2 MiB to 19.4 KiB beyond the two loaded indexes (tools.measure_comparison, Python 3.14).
    """
    if type(limit) is not int or limit < 1:
        raise ValueError("expected a positive row limit")
    matches = filters.matching(rows, cancel=cancel)
    count = 0

    def counted() -> Iterator[FolderChange]:
        nonlocal count
        for row in matches:
            count += 1
            yield row

    if csv is None:
        selected = heapq.nsmallest(limit, counted(), key=_magnitude_order)
        _check(cancel)
    elif cancel is None:
        selected = sorted(matches, key=_magnitude_order)
        count = export.export_changes_csv(selected, csv)
        selected = selected[:limit]
    else:
        ordered = _rank_runs(matches, limit, cancel)
        selected = []
        fields = _capture_preview(ordered, selected, limit)
        try:
            count = export._write_csv(csv, export.CHANGE_COLUMNS, fields, cancel=cancel)
        except InterruptedError:
            _check(cancel)  # Translate only an explicit stop request. Other I/O errors still propagate.
            raise
    return ChangeReport(count, tuple(selected))
