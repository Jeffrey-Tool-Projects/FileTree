"""Scans keep equal immutable values (names, times, sizes) as one object, without changing what they record.

Everything here is created under pytest's temporary folder.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pytest

from je_file_tree.core import scanner
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import ScanCancelledError, ScanOptions, _drain, _SharedValues, scan
from je_file_tree.core.snapshot import pack_snapshot


def _file(name: str, size: int, modified: float, allocated: int | None = None) -> Node:
    return Node(name, False, size=size, file_count=1, modified=modified,
                allocated=size if allocated is None else allocated)


# --- the pool itself ----------------------------------------------------------------------------


def test_equal_values_become_one_object_and_nothing_else_changes():
    first = [_file("same.txt", 10**12 + 7, 1_700_000_000.5), _file("other.txt", 300, 1_700_000_000.5)]
    second = [_file("".join(["same", ".txt"]), int(str(10**12 + 7)), float("1700000000.5"), 4096)]
    shared = _SharedValues(16)
    shared.share(first)
    shared.share(second)
    assert second[0].name is first[0].name and second[0].size is first[0].size
    assert first[1].modified is first[0].modified, "times are shared within a folder"
    assert [(n.name, n.size, n.modified, n.allocated) for n in first + second] == [
        ("same.txt", 10**12 + 7, 1_700_000_000.5, 10**12 + 7), ("other.txt", 300, 1_700_000_000.5, 300),
        ("same.txt", 10**12 + 7, 1_700_000_000.5, 4096)]


def test_zero_times_small_ints_and_other_types_are_left_alone():
    negative_zero, zero = -0.0, 0.0
    children = [_file("a", 5, zero), _file("b", 5, negative_zero), _file("c", 1, 1.0), _file("d", 2, 2.0)]
    _SharedValues(16).share(children)
    assert str(children[1].modified) == "-0.0" and str(children[0].modified) == "0.0"
    assert type(children[2].modified) is float and type(children[2].size) is int
    assert children[2].size == 1 and children[2].modified == 1.0, "1 and 1.0 are kept in separate pools"


def test_pools_stay_bounded_and_start_over_when_full():
    shared = _SharedValues(4)
    for folder in range(50):
        shared.share([_file(f"n{folder}-{index}", 1000 + folder * 10 + index, folder + index / 10, 9000 + folder)
                      for index in range(4)])
        assert len(shared._names) <= 2 * 4 and len(shared._amounts) <= 2 * 2 * 4 and len(shared._times) <= 4


def test_rows_share_names_and_times_and_wide_listings_are_only_drained():
    shared = _SharedValues(3)
    name = "".join(["dup", "e"])
    rows = [(name, 0, 1, 5.5, b"s1", 32), ("".join(["dup", "e"]), 0, 1, float("5.5"), b"s2", 32)]
    taken = list(shared.rows(rows))
    assert rows == [] and taken[1][0] is taken[0][0] and taken[1][3] is taken[0][3]
    assert [row[4] for row in taken] == [b"s1", b"s2"], "snapshots pass through untouched"
    wide = [(f"w{index}", 0, 1, 1.5, b"s", 32) for index in range(4)]
    copy = list(wide)
    assert list(shared.rows(wide)) == copy and wide == []


def test_drain_empties_a_list_in_order_and_reads_anything_else_as_it_is():
    rows = [1, 2, 3]
    assert list(_drain(rows)) == [1, 2, 3] and rows == []
    assert list(_drain((4, 5))) == [4, 5] and list(_drain(iter([6]))) == [6]


# --- scans --------------------------------------------------------------------------------------


@pytest.fixture
def repeated(tmp_path: Path) -> Path:
    """Folders with the same names, equal sizes above the small-int cache and equal times."""
    root = tmp_path / "repeated"
    for folder in range(3):
        place = root / f"folder{folder}" / "nested"
        place.mkdir(parents=True)
        for index in range(6):
            for target in (place.parent, place):
                path = target / f"same-{index}.txt"
                path.write_bytes(b"x" * (1000 + index))
                os.utime(path, ns=(1_600_000_000_000_000_000, 1_650_000_000_123_456_700))
    (root / "folder0" / "unique-name.bin").write_bytes(b"u" * 5000)
    os.link(root / "folder0" / "same-0.txt", root / "folder0" / "hard-link.txt")
    return root


def _flat(root: Node) -> list[tuple]:
    return sorted((node.path, node.is_dir, node.is_link, node.size, node.allocated, node.file_count, node.dir_count,
                   node.modified, node.error, node.snapshot, node.owner, node.accounting,
                   [child.name for child in node.children]) for node in root.iter_nodes())


class _Unshared(_SharedValues):
    """What a scan recorded before values were shared: drain the rows, share nothing."""

    def rows(self, rows):
        return _drain(rows)

    def share(self, children, *, names_and_times=True):
        return None


CHOICES = [{}, {"workers": 1}, {"count_hard_links": True}, {"file_times": True}]


def compare_shared_and_unshared(path: Path, monkeypatch: pytest.MonkeyPatch, choices: dict) -> None:
    """The tree of a scan that shares values equals the tree of one that shares none, field by field."""
    shared = scan(path, options=ScanOptions(**choices))
    monkeypatch.setattr(scanner, "_SharedValues", _Unshared)
    plain = scan(path, options=ScanOptions(**choices))
    assert _flat(shared.root) == _flat(plain.root)
    assert (shared.root.size, shared.root.allocated, shared.root.file_count) == (
        plain.root.size, plain.root.allocated, plain.root.file_count)
    assert shared.root.accounting == plain.root.accounting


@pytest.mark.parametrize("choices", CHOICES)
def test_a_shared_python_scan_records_exactly_what_an_unshared_one_records(repeated, monkeypatch, choices):
    compare_shared_and_unshared(repeated, monkeypatch, choices)


def check_equal_values_are_shared(result: scanner.ScanResult) -> None:
    """Equal names, sizes and times are one object, and still what ``os.lstat`` reports."""
    folders = sorted((child for child in result.root.children if child.is_dir), key=lambda node: node.name)
    files = [sorted((c for c in folder.children if not c.is_dir), key=lambda node: node.name) for folder in folders]
    first, second = (next(c for c in group if c.name == "same-3.txt") for group in files[:2])
    assert first.name is second.name and first.size is second.size, "equal names and sizes are one object"
    same_folder = [c for c in files[1] if c.name.startswith("same-")]
    assert all(c.modified is same_folder[0].modified for c in same_folder), "equal times in a folder are one"
    for folder in folders:
        for node in folder.iter_nodes():
            if node.is_dir:
                continue
            info = os.lstat(node.path)
            assert (node.size, node.modified) == (info.st_size, info.st_mtime)
            if sys.platform == "win32":
                assert node.snapshot == pack_snapshot(info), "identity snapshots are untouched"


def test_equal_values_are_one_object_in_a_python_scan(repeated):
    check_equal_values_are_shared(scan(repeated, options=ScanOptions(workers=1)))


def test_a_cancelled_scan_keeps_consistent_partial_values(repeated, monkeypatch):
    cancel = threading.Event()
    original = _SharedValues.share

    def share_then_cancel(self, children, *, names_and_times=True):
        original(self, children, names_and_times=names_and_times)
        cancel.set()

    monkeypatch.setattr(_SharedValues, "share", share_then_cancel)
    try:
        root = scan(repeated, options=ScanOptions(workers=2), cancel=cancel).root
    except ScanCancelledError as error:
        root = error.partial.root if error.partial is not None else None
    assert root is not None
    for node in root.iter_nodes():
        if not node.is_dir and os.path.exists(node.path):
            info = os.lstat(node.path)
            assert (node.size, node.modified) == (info.st_size, info.st_mtime)
