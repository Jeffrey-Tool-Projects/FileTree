"""Put saved scans of several computers side by side, folder by folder; only numbers and text, never entries.

A saved scan (*Export → Folder tree (JSON)*) holds folder paths below its own scanned folder. Folders are matched
by those paths, so ``Users/me/Downloads`` of two computers shares a row. Only the imported JSON file itself
has a local identity, used to protect it when saving reports.
"""

from __future__ import annotations

import heapq
import os
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from je_file_tree.core.compare import SavedScan, comparison_depth, load_saved, select_scan_input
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


def configured_input_root() -> Path | None:
    """Resolve the optional input directory for scans and limits supplied on a command line."""
    configured = os.getenv("FILETREE_SCAN_INPUT_ROOT")
    if configured is None:
        return None
    root = Path(configured)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("FILETREE_SCAN_INPUT_ROOT must be an absolute path to an existing directory")
    return root.resolve(strict=True)


def select_import(file: str | os.PathLike[str], *, input_root: Path | None = None) -> ReportInput:
    """Check an overview or offline comparison input before reading any of the scans."""
    return select_scan_input(file, input_root=input_root, max_bytes=MAX_BYTES)


def import_scan(file: str | os.PathLike[str], *, cancel: threading.Event | None = None,
                input_root: Path | None = None, selected: ReportInput | None = None) -> ImportedScan:
    """Read a saved scan; its file name is the first label. Raises ``SavedScanError`` or ``OSError``."""
    path = Path(file)
    selected = selected or select_import(path, input_root=input_root)
    scan = load_saved(path, max_bytes=MAX_BYTES, cancel=cancel, expected=selected, input_root=input_root)
    return ImportedScan(path.stem[:MAX_LABEL] or "scan", scan, scan.source)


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
    indexes = tuple(item.scan for item in scans)
    common = comparison_depth(*indexes)
    if common is not None:
        depth = min(depth, common)
    count = 0

    def first_visible_names() -> Iterator[tuple[str, str]]:
        nonlocal count
        for index, scan in enumerate(indexes):
            earlier = indexes[:index]
            for key, folder in scan.folders.items():
                give_way()
                if cancel is not None and cancel.is_set():
                    return
                if folder.depth > depth:
                    continue
                for other in earlier:
                    previous = other.folders.get(key)
                    if previous is not None and previous.depth <= depth:
                        break
                else:
                    count += 1
                    yield key, folder.path

    # Ranking before building 1,000 rows cut peak allocations for two 100,000-folder scans from 5.50 to 0.33 MiB.
    selected = heapq.nsmallest(limit, first_visible_names(),
                               key=lambda pair: (-_largest(indexes, pair[0]), pair[1].lower()))
    if cancel is not None and cancel.is_set():
        return None
    rows = tuple(_rows(indexes, selected, cancel))
    if cancel is not None and cancel.is_set():
        return None
    return Overview(tuple(scans), rows, count, depth)


def _largest(scans: Sequence[SavedScan], key: str) -> int:
    largest = None
    for scan in scans:
        folder = scan.folders.get(key)
        if folder is not None and (largest is None or folder.size > largest) and scan.knows(key):
            largest = folder.size
    return largest or 0


def _rows(scans: Sequence[SavedScan], names: Sequence[tuple[str, str]],
          cancel: threading.Event | None) -> Iterator[OverviewRow]:
    for key, path in names:
        give_way()
        if cancel is not None and cancel.is_set():
            return
        sizes = []
        unknown = []
        for column, scan in enumerate(scans):
            if not scan.knows(key):
                unknown.append(column)
                sizes.append(None)
                continue
            folder = scan.folders.get(key)
            sizes.append(None if folder is None else folder.size)
        yield OverviewRow(path, tuple(sizes), tuple(unknown))
