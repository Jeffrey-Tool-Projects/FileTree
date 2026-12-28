"""Filter folder changes and rank the same matches for previews and full CSV reports."""

from __future__ import annotations

import heapq
import os
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import islice

from je_file_tree.core import export
from je_file_tree.core.compare import FolderChange, _check

CHANGE_KINDS = ("all", "growth", "shrink", "added", "removed")

# In five 120,000-folder exports, batches this size cut the median worst Qt timer gap
# from 370 to 33 ms. Merging took 0.9 s longer overall, so the CLI still uses a single sort.
_RUN_SIZE = 8192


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


def _magnitude_order(row: FolderChange) -> tuple[int, int, str, str]:
    change = row.change
    return -abs(change), -change, row.path.lower(), row.path


def _rank_runs(rows: Iterator[FolderChange], cancel: threading.Event) -> Iterator[FolderChange]:
    """Finish reading before opening the CSV, then merge in source order for equal keys."""
    runs: list[Iterator[FolderChange]] = []
    while True:
        run = list(islice(rows, _RUN_SIZE))
        _check(cancel)
        if not run:
            return runs[0] if len(runs) == 1 else heapq.merge(*runs, key=_magnitude_order)
        run.sort(key=_magnitude_order)
        _check(cancel)
        runs.append(iter(run))


def _capture_preview(rows: Iterator[FolderChange], preview: list[FolderChange], limit: int) -> Iterator[FolderChange]:
    for row in rows:
        if len(preview) < limit:
            preview.append(row)
        yield row


def collect_changes(rows: Iterable[FolderChange], *, limit: int, filters: ChangeFilter = ChangeFilter(),
                    csv: str | os.PathLike[str] | None = None, cancel: threading.Event | None = None) -> ChangeReport:
    """Rank every match and retain at most limit rows. Cancellation raises ComparisonCancelledError.

    With 100,000 changed folders and --limit 20, the heap reduced peak Python allocations for the preview
    from 24.2 MiB to 19.4 KiB beyond the two loaded indexes (tools.measure_comparison, Python 3.14).
    """
    if type(limit) is not int or limit < 1:
        raise ValueError("expected a positive row limit")
    count = 0

    def counted() -> Iterator[FolderChange]:
        nonlocal count
        for row in filters.matching(rows, cancel=cancel):
            count += 1
            yield row

    if csv is None:
        selected = heapq.nsmallest(limit, counted(), key=_magnitude_order)
        _check(cancel)
    elif cancel is None:
        selected = sorted(counted(), key=_magnitude_order)
        export.export_changes_csv(selected, csv)
        selected = selected[:limit]
    else:
        ordered = _rank_runs(counted(), cancel)
        selected = []
        try:
            export.export_changes_csv(_capture_preview(ordered, selected, limit), csv, cancel=cancel)
        except InterruptedError:
            _check(cancel)  # Translate only an explicit stop request. Other I/O errors still propagate.
            raise
    return ChangeReport(count, tuple(selected))
