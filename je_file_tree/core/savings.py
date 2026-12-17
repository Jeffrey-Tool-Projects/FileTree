"""Conservative file-data recovery estimates for a reviewed selection."""

from __future__ import annotations

import shutil
import sys
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field

from je_file_tree.core.node import Node, outermost
from je_file_tree.core.pacing import give_way
from je_file_tree.core.snapshot import ALLOCATION_LENGTHS, NO_FILE_NUMBER, allocation_identity, unpack_allocation

_ELSEWHERE = 0x1000 | 0x40000 | 0x400000
_STEP = 1024  # selected entries between two looks at cancellation and the window gate


@dataclass(frozen=True, slots=True)
class Savings:
    """Logical named bytes, unique allocation, recovery range and current OS-reported free space.

    The recovery range concerns file data after emptying Trash, not immediate free space. Filesystem
    snapshots, shared extents and directory metadata cannot be measured from a scan; no positive lower
    bound is promised. Windows ordinary allocation is cluster-rounded; macOS allocation does not
    identify APFS shared extents or retained snapshots. Both remain explicitly uncertain.
    """

    logical: int
    allocated: int
    recoverable_min: int
    recoverable_max: int | None
    free_now: int | None
    uncertain: bool


def estimate_savings(nodes: Sequence[Node], *, root: Node | None = None,
                     cancel: threading.Event | None = None, measure_free: bool = True) -> Savings | None:
    """Estimate on a worker; collapse overlaps and release hard-link data only if every name is selected.

    A review passes its checked rows as ``Outermost``, so they are not reduced again. The walk gives
    way to the window every ``_STEP`` selected entries as well as once per folder: a flat 500,000-file
    selection otherwise held the interpreter while the review dialog was shown (display median
    532.7 ms before, 23.8 ms after; Windows, offscreen, 2026-12-17, U-20261217-60).
    """
    if cancel is not None and cancel.is_set():
        return None
    chosen = outermost(nodes)
    counter = _count(chosen, cancel)
    if counter is None:
        return None
    for selected_names, total_names, size in counter.links.values():
        counter.allocated += size
        if selected_names >= total_names:
            counter.recoverable += size
    if cancel is not None and cancel.is_set():
        return None
    free_now = _free_space(root, chosen) if measure_free else None
    if cancel is not None and cancel.is_set():
        return None
    return Savings(counter.logical, counter.allocated, 0, None if counter.unknown else counter.recoverable,
                   free_now, counter.uncertain or counter.unknown)


def _count(chosen: list[Node], cancel: threading.Event | None) -> _Counter | None:
    """Add up every selected file once; None when cancelled.

    Recorded single-link files, the common case, are summed in local variables (``_plain``): 500,000
    files took 216-234 ms through a counter method per file and 130-145 ms inline (U-20261217-85).
    """
    counter = _Counter()
    for start in range(0, len(chosen), _STEP):
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        rest = _plain(chosen[start:start + _STEP], counter)
        for selected in rest:
            if not selected.is_dir:
                _add_entry(counter, selected)
                continue
            for node in selected.iter_nodes():
                if cancel is not None and cancel.is_set():
                    return None
                if node.is_dir:
                    give_way()
                _add_entry(counter, node)
    return counter


def _plain(batch: list[Node], counter: _Counter) -> list[Node]:
    """Count recorded files of ``batch`` into ``counter``; return the folders and other entries left over."""
    rest = []
    logical = plain = 0
    uncertain = False
    for selected in batch:
        snapshot = selected.snapshot
        if selected.is_dir or selected.is_link or selected.error is not None or snapshot is None:
            rest.append(selected)
            continue
        if len(snapshot) not in ALLOCATION_LENGTHS:
            raise ValueError("Invalid filesystem snapshot length")
        device, inode, attributes, links = unpack_allocation(snapshot)
        logical += selected.size
        if attributes & _ELSEWHERE:
            uncertain = True
        if links == 1 and inode != NO_FILE_NUMBER:
            plain += selected.allocated
        else:
            counter._add_identity(selected, device, inode, links)
    counter.logical += logical
    counter.allocated += plain
    counter.recoverable += plain
    counter.uncertain = counter.uncertain or uncertain
    return rest


def _add_entry(counter: _Counter, node: Node) -> None:
    if node.error is not None:
        counter.unknown = True
    if not node.is_dir and not node.is_link:
        counter.add_file(node)


def _free_space(root: Node | None, chosen: list[Node]) -> int | None:
    path = root.path if root is not None else chosen[0].path if chosen else None
    try:
        return shutil.disk_usage(path).free if path is not None else None
    except OSError:
        return None


@dataclass(slots=True)
class _Counter:
    logical: int = 0
    allocated: int = 0
    recoverable: int = 0
    unknown: bool = False
    uncertain: bool = field(default_factory=lambda: sys.platform in ("win32", "darwin"))
    links: dict[tuple[int, bytes], list[int]] = field(default_factory=dict)

    def _add_identity(self, node: Node, device: int, inode: bytes, links: int) -> None:
        if inode == NO_FILE_NUMBER or not links:
            self.unknown = True
        if links > 1 and inode != NO_FILE_NUMBER:
            counts = self.links.setdefault((device, inode), [0, links, node.allocated])
            counts[0] += 1
            counts[1] = max(counts[1], links)
            counts[2] = max(counts[2], node.allocated)
        else:
            self.allocated += node.allocated
            self.recoverable += node.allocated

    def add_file(self, node: Node) -> None:
        self.logical += node.size
        if node.snapshot is None:
            self.unknown = True
            self.allocated += node.allocated
            return
        device, inode, attributes, links = allocation_identity(node.snapshot)
        if attributes & _ELSEWHERE:
            self.uncertain = True
        self._add_identity(node, device, inode, links)
