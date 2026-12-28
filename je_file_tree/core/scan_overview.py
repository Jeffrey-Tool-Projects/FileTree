"""Put saved scans of several computers side by side, folder by folder; only numbers and text, never entries.

A saved scan (*Export → Folder tree (JSON)*) holds folder paths below its own scanned folder. Folders are matched
by those paths, so ``Users/me/Downloads`` of two computers shares a row. Only the imported JSON file itself
has a local identity, used to protect it when saving reports.
"""

from __future__ import annotations

import heapq
import os
import stat
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from je_file_tree.core.compare import SavedScan, SavedScanError, comparison_depth, load_saved
from je_file_tree.core.export import ReportInput
from je_file_tree.core.pacing import give_way

MAX_SCANS = 16
MAX_LABEL = 80
MAX_BYTES = 512 << 20
DEFAULT_ROWS = 1000
DEFAULT_DEPTH = 2


@dataclass(frozen=True, slots=True)
class ImportedScan:
    """One computer's saved scan under the name it is shown by."""

    label: str
    scan: SavedScan
    source: ReportInput | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class OverviewRow:
    """One folder path and its size in every scan (None where the scan does not have it)."""

    path: str
    sizes: tuple[int | None, ...]
    unknown_columns: tuple[int, ...] = ()

    @property
    def largest(self) -> int:
        """The largest of its sizes."""
        return max((size for size in self.sizes if size is not None), default=0)

    @property
    def spread(self) -> int | None:
        """A confirmed absence contributes zero. An unreadable folder leaves the spread unknown."""
        if self.unknown_columns:
            return None
        known = [size or 0 for size in self.sizes]
        return max(known) - min(known)


@dataclass(frozen=True, slots=True)
class Overview:
    """The largest folders, and how many there are in all at the chosen depth."""

    scans: tuple[ImportedScan, ...]
    rows: tuple[OverviewRow, ...]
    count: int
    depth: int


def import_scan(file: str | os.PathLike[str], *, cancel: threading.Event | None = None) -> ImportedScan:
    """Read a saved scan; its file name is the first label. Raises ``SavedScanError`` or ``OSError``."""
    path = Path(file)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise SavedScanError("expected a regular scan file")
    if info.st_size > MAX_BYTES:
        raise SavedScanError("the file is too large")
    source = ReportInput(os.path.realpath(path), info)
    scan = load_saved(path, max_bytes=MAX_BYTES, cancel=cancel, expected=info)
    return ImportedScan(path.stem[:MAX_LABEL] or "scan", scan, source)


def unique_label(label: str, taken: Sequence[str]) -> str:
    """``label``, numbered when another scan already has it."""
    label = " ".join(label.split())[:MAX_LABEL] or "scan"
    if label not in taken:
        return label
    number = 2
    while f"{label} ({number})" in taken:
        number += 1
    return f"{label} ({number})"


def overview(scans: Sequence[ImportedScan], *, depth: int = DEFAULT_DEPTH, limit: int = DEFAULT_ROWS,
             cancel: threading.Event | None = None) -> Overview | None:
    """The folders down to ``depth`` levels, the largest first; None once cancelled."""
    if not 1 <= len(scans) <= MAX_SCANS or depth < 0 or limit < 1:
        raise ValueError("unusable overview")
    common = comparison_depth(*(item.scan for item in scans))
    if common is not None:
        depth = min(depth, common)
    names: dict[str, str] = {}
    for item in scans:
        for key, folder in item.scan.folders.items():
            give_way()
            if cancel is not None and cancel.is_set():
                return None
            if folder.depth <= depth:
                names.setdefault(key, folder.path)
    rows = heapq.nsmallest(limit, _rows(scans, names, cancel), key=lambda row: (-row.largest, row.path.lower()))
    if cancel is not None and cancel.is_set():
        return None
    return Overview(tuple(scans), tuple(rows), len(names), depth)


def _rows(scans: Sequence[ImportedScan], names: dict[str, str],
          cancel: threading.Event | None) -> Iterator[OverviewRow]:
    for key, path in names.items():
        give_way()
        if cancel is not None and cancel.is_set():
            return
        sizes = []
        unknown = []
        for column, item in enumerate(scans):
            if not item.scan.knows(key):
                unknown.append(column)
                sizes.append(None)
                continue
            folder = item.scan.folders.get(key)
            sizes.append(None if folder is None else folder.size)
        yield OverviewRow(path, tuple(sizes), tuple(unknown))
