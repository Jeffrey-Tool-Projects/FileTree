"""Recovery ranges account for shared names, special allocation and incomplete snapshots."""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace

from je_file_tree.core.allocation import estimate_savings
from je_file_tree.core.node import Node, Outermost, outermost
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.core.snapshot import allocation_identity, pack_snapshot, unpack_snapshot


def test_allocation_fields_keep_wide_file_numbers_attributes_and_optional_times():
    source = SimpleNamespace(st_dev=7, st_ino=(1 << 100) + 101, st_size=1024, st_mode=0o100644, st_nlink=3,
                             st_mtime_ns=24, st_ctime_ns=35, st_file_attributes=0x400000, st_atime=7, st_ctime=8)
    for capture_times in (False, True):
        data = pack_snapshot(source, file_times=capture_times)
        info = unpack_snapshot(data)
        device, inode, attributes, links = allocation_identity(data)
        assert (device, int.from_bytes(inode, "little")) == info.identity
        assert (attributes, links) == (info.attributes, info.links)


def test_overlapping_selection_and_hard_links_count_allocation_once(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    first = folder / "first"
    first.write_bytes(b"data" * 4096)
    os.link(first, folder / "second")
    root = scan(tmp_path).root
    directory = root.children[0]
    one = directory.children[0]
    selected = estimate_savings([directory, one], root=root)
    assert selected.logical == first.stat().st_size * 2
    assert selected.allocated == one.allocated
    assert selected.recoverable_min == 0 and selected.recoverable_max == one.allocated
    only_one_name = estimate_savings([one], root=root)
    assert only_one_name.allocated == one.allocated
    assert only_one_name.recoverable_max == 0, "the other hard-link name still holds the file data"


def test_hard_link_outside_the_scan_cannot_be_offered_as_recoverable(tmp_path: Path) -> None:
    folder = tmp_path / "scan"
    folder.mkdir()
    file = folder / "file"
    file.write_bytes(b"data" * 4096)
    os.link(file, tmp_path / "outside")
    root = scan(folder).root
    value = estimate_savings(root.children, root=root)
    assert value.logical > 0 and value.allocated > 0
    assert value.recoverable_max == 0


def test_partial_and_unverified_selections_report_unknown(tmp_path: Path) -> None:
    (tmp_path / "cache" / "skipped").mkdir(parents=True)
    root = scan(tmp_path, options=ScanOptions(exclude=("skipped",))).root
    assert estimate_savings(root.children, root=root).recoverable_max is None
    assert estimate_savings([Node("file", False, size=10, allocated=4096)]).recoverable_max is None


def _special(attributes: int, allocated: int) -> Node:
    info = SimpleNamespace(st_dev=1, st_ino=2, st_size=1 << 20, st_mode=0o100644, st_mtime_ns=1,
                           st_ctime_ns=1, st_nlink=1, st_file_attributes=attributes)
    return Node("special", False, size=info.st_size, allocated=allocated, snapshot=pack_snapshot(info))


def test_compressed_sparse_and_cloud_files_use_allocation_not_logical_size() -> None:
    for attributes in (0x800, 0x200):
        node = _special(attributes, 4096)
        value = estimate_savings([node])
        assert value.logical == 1 << 20 and value.allocated == 4096
        assert value.recoverable_max == 4096
    for attributes in (0x1000, 0x40000, 0x400000):
        value = estimate_savings([_special(attributes, 0)])
        assert value.logical == 1 << 20 and value.allocated == 0
        assert value.recoverable_max == 0 and value.uncertain


def test_free_space_is_the_os_measurement_and_cancel_has_no_result(tmp_path: Path) -> None:
    (tmp_path / "file").write_bytes(b"data")
    root = scan(tmp_path).root
    value = estimate_savings(root.children, root=root)
    assert value.free_now is not None and 0 <= value.free_now <= shutil.disk_usage(tmp_path).total
    cancel = threading.Event()
    cancel.set()
    assert estimate_savings(root.children, cancel=cancel) is None


def test_cancel_during_disk_query_discards_reply_even_for_empty_selection(tmp_path, monkeypatch):
    cancel = threading.Event()
    root = Node(str(tmp_path), True)
    reads = []

    def usage(path):
        reads.append(path)
        cancel.set()
        return SimpleNamespace(free=10)

    monkeypatch.setattr(shutil, "disk_usage", usage)
    assert estimate_savings([], root=root, cancel=cancel) is None
    assert estimate_savings([], root=root, cancel=cancel) is None
    assert reads == [str(tmp_path)]


def _flat_files(count: int, *, links: int = 1) -> tuple[Node, list[Node]]:
    root = Node("flat-root", True, children=[])
    info = SimpleNamespace(st_mode=0o100644, st_dev=1, st_size=1, st_mtime_ns=1, st_ctime_ns=1, st_nlink=links)
    for number in range(count):
        info.st_ino = number + 1 if links == 1 else 7
        root.children.append(Node(f"f{number}", False, size=1, allocated=4096, parent=root,
                                  snapshot=pack_snapshot(info)))
    return root, root.children


def test_distinct_selection_matches_the_deduplicating_estimate() -> None:
    root, files = _flat_files(3000)
    files[5].error = "unreadable"
    files[6].snapshot = None
    expected = estimate_savings(files, root=root, measure_free=False)
    assert estimate_savings(Outermost(files), root=root, measure_free=False) == expected
    _, shared = _flat_files(4, links=4)
    assert (estimate_savings(Outermost(shared), measure_free=False)
            == estimate_savings(shared, measure_free=False))


def test_outermost_marker_skips_the_reduction_only_when_given() -> None:
    root, files = _flat_files(3)
    nested = Node("folder", True, parent=root, children=[])
    inner = Node("inner", False, parent=nested)
    nested.children.append(inner)
    assert outermost([nested, inner, nested]) == [nested]
    marked = Outermost(files)
    assert outermost(marked) == files and outermost(marked) is not marked


def test_flat_selection_gives_way_to_the_window_and_stops_when_cancelled(monkeypatch) -> None:
    from je_file_tree.core import savings
    _, files = _flat_files(5000)
    steps = []
    monkeypatch.setattr(savings, "give_way", lambda: steps.append(1))
    assert savings.estimate_savings(Outermost(files), measure_free=False).logical == 5000
    assert len(steps) == 5, "one step per 1,024 selected files even without folders"
    cancel = threading.Event()
    monkeypatch.setattr(savings, "give_way", cancel.set)
    assert savings.estimate_savings(Outermost(files), measure_free=False, cancel=cancel) is None


def test_batched_count_matches_mixed_entries_across_batch_edges():
    from je_file_tree.core import savings

    root = Node("R:/root", True, children=[])
    plain = SimpleNamespace(st_mode=0o100644, st_dev=1, st_size=1, st_mtime_ns=1, st_ctime_ns=1, st_nlink=1)
    shared = SimpleNamespace(st_mode=0o100644, st_dev=1, st_ino=999_999, st_size=1, st_mtime_ns=1,
                             st_ctime_ns=1, st_nlink=2)
    entries = []
    for number in range(savings._STEP + 5):  # crosses one batch edge
        plain.st_ino = number + 1
        entries.append(Node(f"f{number}", False, size=3, allocated=8, parent=root, snapshot=pack_snapshot(plain)))
    entries.append(Node("unknown", False, size=5, allocated=16, parent=root))
    entries += [Node(f"link{n}", False, size=2, allocated=32, parent=root, snapshot=pack_snapshot(shared))
                for n in range(2)]
    folder = Node("folder", True, parent=root, children=[])
    folder.children.append(Node("inner", False, size=7, allocated=64, parent=folder))
    entries.append(folder)
    root.children = entries
    result = estimate_savings(Outermost(entries), root=root, measure_free=False)
    files = savings._STEP + 5
    assert result.logical == files * 3 + 5 + 2 * 2 + 7
    assert result.allocated == files * 8 + 16 + 32 + 64
    assert result.recoverable_max is None and result.uncertain, "entries without a snapshot stay unknown"
