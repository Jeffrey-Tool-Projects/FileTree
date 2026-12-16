"""Grids behind the heat maps: bytes by modification day, and folder growth across saved scans.

``modified_heatmap`` walks the scanned tree once, without recursion, giving way to the window once per
folder (``pacing.give_way``). It reads only recorded modification times; nothing on disk is touched.
Rows are weekdays (Monday first, local time) and columns whole weeks ending with the week of ``now``;
files changed earlier, later than ``now`` or without a usable time are counted apart so the totals add
up. ``growth_grid`` turns per-scan child folder sizes into changes between consecutive scans; a change
across an unknown size stays unknown (None), never zero.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way

DAYS = 7


@dataclass(frozen=True, slots=True)
class ModifiedHeatmap:
    """Bytes and file counts per (weekday, week); ``first_day`` is the Monday of column 0."""

    first_day: datetime
    weeks: int
    sizes: tuple[tuple[int, ...], ...]  # [weekday][week]
    counts: tuple[tuple[int, ...], ...]
    older: int  # bytes changed before the first column
    future: int  # bytes with a time after ``now``
    unknown: int  # bytes without a usable time

    def day(self, weekday: int, week: int) -> datetime:
        """The local date of one cell."""
        return self.first_day + timedelta(days=week * DAYS + weekday)


def modified_heatmap(root: Node, now: float, *, weeks: int = 26,
                     cancel: threading.Event | None = None) -> ModifiedHeatmap | None:
    """Sum every regular file's bytes into its modification day; None when ``cancel`` is set."""
    if not 1 <= weeks <= 520:  # noqa: PLR2004 - ten years of columns at most
        raise ValueError(weeks)
    today = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    first = today - timedelta(days=today.weekday() + DAYS * (weeks - 1))
    start, end = first.timestamp(), (today + timedelta(days=1)).timestamp()
    sizes = [[0] * weeks for _ in range(DAYS)]
    counts = [[0] * weeks for _ in range(DAYS)]
    older = future = unknown = 0
    folders = [root]
    while folders:
        folder = folders.pop()
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        for child in folder.children:
            if child.is_dir:
                if not child.is_link:
                    folders.append(child)
                continue
            if child.is_link:
                continue
            stamp = child.modified
            if stamp <= 0:
                unknown += child.size
            elif stamp < start:
                older += child.size
            elif stamp >= end:
                future += child.size
            else:
                offset = (datetime.fromtimestamp(stamp).date() - first.date()).days
                week, weekday = divmod(offset, DAYS)
                sizes[weekday][week] += child.size
                counts[weekday][week] += 1
    return ModifiedHeatmap(first, weeks, tuple(map(tuple, sizes)), tuple(map(tuple, counts)), older, future, unknown)


@dataclass(frozen=True, slots=True)
class GrowthGrid:
    """Changes of the largest child folders between consecutive scans; None where a size is unknown."""

    folders: tuple[str, ...]
    labels: tuple[str, ...]  # one per change column: the later scan of each pair
    changes: tuple[tuple[int | None, ...], ...]  # [folder][column]


def growth_grid(labels: Sequence[str], series: Sequence[tuple[str, Sequence[int | None]]], *,
                limit: int = 12) -> GrowthGrid:
    """``series`` holds each folder's size per scan (in ``labels`` order); keep the ``limit`` busiest folders."""
    if len(labels) < 2:  # noqa: PLR2004 - a change needs two scans
        return GrowthGrid((), (), ())
    rows = []
    for folder, sizes in series:
        if len(sizes) != len(labels):
            raise ValueError("every folder needs one size per scan")
        changes = tuple(None if before is None or after is None else after - before
                        for before, after in zip(sizes, sizes[1:], strict=False))
        rows.append((sum(abs(change) for change in changes if change is not None), folder, changes))
    rows.sort(key=lambda row: (-row[0], row[1]))
    kept = rows[:limit]
    return GrowthGrid(tuple(row[1] for row in kept), tuple(labels[1:]), tuple(row[2] for row in kept))
