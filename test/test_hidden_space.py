"""Space outside the files: every source is read or stays unknown, and nothing is guessed from the remainder."""

from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import replace

import pytest

from je_file_tree.core import hidden_space
from je_file_tree.core.capacity import CapacityLedger
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.hidden_space import (
    COMPONENT_STORE, FILE_TABLE, FOLDER_INDEXES, HIBERNATION, JOURNAL, NEEDS_RIGHTS, PAGE_FILES, RESERVED,
    RESTORE_POINTS, SMALL_FILES, UNAVAILABLE, HiddenSpace, SpaceItem, can_explain, explain, parse_restore_points,
)
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows volume figures")
VOLUME = "{11111111-2222-3333-4444-555555555555}"


def ledger(used: int = 1000, seen: int = 400, status: str = "estimated", *, unread: int = 0,
           pending: int = 0) -> CapacityLedger:
    coverage = Coverage(0, 1, 0, unread, pending, frozenset())
    unique = None if unread else seen  # an unreadable folder has no identity
    return CapacityLedger(2000, used, 1000, 0, 400, unique, 0, 0, True, 0, 0, coverage, status, None, 0.0,
                          seen_allocated=seen)


@pytest.fixture
def volume(monkeypatch):
    """A made-up drive: no real volume, sample or system program is asked."""
    items = {RESERVED: 100, FILE_TABLE: 50, JOURNAL: 5}
    monkeypatch.setattr(hidden_space, "_volume_items", lambda _path: [SpaceItem(k, v) for k, v in items.items()])
    monkeypatch.setattr(hidden_space, "_small_files",
                        lambda files, _cancel: SpaceItem(SMALL_FILES, -10, count=len(files)))
    monkeypatch.setattr(hidden_space, "_restore_points", lambda _path, administrator, _cancel:
                        SpaceItem(RESTORE_POINTS, 200, count=2) if administrator
                        else SpaceItem(RESTORE_POINTS, None, NEEDS_RIGHTS))


def by_key(items) -> dict[str, SpaceItem]:
    return {item.key: item for item in items}


def test_sum_of_the_parts_and_the_rest(tmp_path, volume) -> None:
    (tmp_path / "small").write_bytes(b"1" * 10)
    space = explain(scan(tmp_path).root, ledger(), administrator=True)
    found = by_key(space.outside)
    assert set(found) == {RESTORE_POINTS, RESERVED, FILE_TABLE, JOURNAL, FOLDER_INDEXES, SMALL_FILES}
    assert space.difference == 600
    assert space.known == sum(item.size for item in space.outside)
    assert space.rest == space.difference - space.known


def test_without_rights_restore_points_are_unknown_and_not_zero(tmp_path, volume) -> None:
    allowed = explain(scan(tmp_path).root, ledger(unread=3), administrator=True)
    space = explain(scan(tmp_path).root, ledger(unread=3), administrator=False)
    item = by_key(space.outside)[RESTORE_POINTS]
    assert item.size is None and item.problem == NEEDS_RIGHTS
    assert space.rest == allowed.rest + 200 and space.unread == 3


def test_restore_points_the_scan_already_read_do_not_count_twice(tmp_path, volume) -> None:
    folder = tmp_path / "System Volume Information"
    folder.mkdir()
    (folder / "copy").write_bytes(b"1" * 5000)
    space = explain(scan(tmp_path).root, ledger(), administrator=True)
    assert RESTORE_POINTS not in by_key(space.outside) and by_key(space.inside)[RESTORE_POINTS].size == 200


def test_no_restore_points_is_said_where_the_difference_is_explained(tmp_path, volume, monkeypatch) -> None:
    folder = tmp_path / "System Volume Information"
    folder.mkdir()
    (folder / "settings").write_bytes(b"1")
    monkeypatch.setattr(hidden_space, "_restore_points", lambda *_args: SpaceItem(RESTORE_POINTS, 0, count=0))
    space = explain(scan(tmp_path).root, ledger(), administrator=True)
    assert by_key(space.outside)[RESTORE_POINTS].size == 0 and not space.inside


def test_canceled_reading_gives_nothing(tmp_path, volume) -> None:
    cancel = threading.Event()
    cancel.set()
    assert explain(scan(tmp_path).root, ledger(), administrator=True, cancel=cancel) is None


def test_component_store_counts_only_what_is_its_own(tmp_path, volume, monkeypatch) -> None:
    store = tmp_path / "Windows" / "WinSxS"
    store.mkdir(parents=True)
    (store / "own").write_bytes(b"1" * 9000)
    (store / "first").write_bytes(b"2" * 9000)
    os.link(store / "first", store / "second")  # two names, both in the store: once
    (store / "shared").write_bytes(b"3" * 9000)
    os.link(store / "shared", tmp_path / "Windows" / "shared.dll")  # Windows' own file: not at all
    (tmp_path / "hiberfil.sys").write_bytes(b"4" * 5000)
    for name in ("pagefile.sys", "swapfile.sys"):
        (tmp_path / name).write_bytes(b"5" * 5000)
    root = scan(tmp_path).root
    monkeypatch.setattr(hidden_space, "_store_folder", lambda _root: next(
        node for node in root.iter_nodes() if node.name == "WinSxS"))
    inside = by_key(explain(root, ledger(), administrator=True).inside)
    one = next(node for node in root.iter_nodes() if node.name == "own").allocated
    assert (inside[COMPONENT_STORE].size, inside[COMPONENT_STORE].listed) == (2 * one, 4 * one)
    assert inside[HIBERNATION].size and inside[PAGE_FILES].size == 2 * inside[HIBERNATION].size


def test_store_is_looked_for_only_on_the_windows_drive(monkeypatch) -> None:
    monkeypatch.setenv("SYSTEMROOT", "C:\\Windows")
    root = Node("D:\\", True)
    assert hidden_space._store_folder(root) is None


def answer(**changes) -> str:
    data = {"storage": [{"volume": f"\\\\?\\Volume{VOLUME}\\", "allocated": 700, "most": 900},
                        {"volume": "\\\\?\\Volume{other}\\", "allocated": 5000, "most": 9000}],
            "copies": [{"volume": f"\\\\?\\Volume{VOLUME.upper()}\\"}, {"volume": "\\\\?\\Volume{other}\\"}]}
    return json.dumps(data | changes)


def test_restore_points_of_this_drive_only() -> None:
    item = parse_restore_points(answer(), VOLUME)
    assert (item.size, item.count) == (700, 1)
    none = parse_restore_points(answer(storage=[], copies=[]), VOLUME)
    assert (none.size, none.count) == (0, 0)  # Windows said there are none: that is known


@pytest.mark.parametrize("text", ["", "[]", "{}", '{"storage": 1, "copies": []}', answer(storage=[{"allocated": None}]),
                                  answer(storage=[{"volume": VOLUME, "allocated": True}]),
                                  answer(storage=[{"volume": VOLUME, "allocated": -1}])])
def test_an_unexpected_answer_is_refused(text) -> None:
    with pytest.raises(ValueError):
        parse_restore_points(text, VOLUME)


def test_a_failed_query_stays_unknown(monkeypatch) -> None:
    from je_file_tree.core import windows_trash

    def refuse(_path):
        raise OSError("no such volume")
    monkeypatch.setattr(windows_trash, "_volume", refuse)
    item = hidden_space._restore_points("X:\\", True, None)
    assert item.size is None and item.problem == UNAVAILABLE


@pytest.mark.parametrize("error", [OSError, ValueError, AttributeError])
def test_a_figure_that_cannot_be_read_stays_unknown(error) -> None:
    def read(_path):
        raise error("not on this Windows")
    item = hidden_space._item(RESERVED, read, "X:\\")
    assert item.size is None and item.problem == UNAVAILABLE


def test_small_files_are_estimated_from_what_a_sample_takes(tmp_path, monkeypatch) -> None:
    from je_file_tree.core import windows_allocation

    for number in range(8):
        (tmp_path / f"{number}").write_bytes(b"1" * 100)
    files = [node for node in scan(tmp_path).root.iter_nodes() if not node.is_dir]
    counted = sum(node.allocated for node in files)
    # every second file lives in the file table
    monkeypatch.setattr(windows_allocation, "allocated_bytes",
                        lambda path: 104 if int(os.path.basename(path)) % 2 else 1 << 20)
    asked = hidden_space._small_files([replace_allocated(node, 1 << 20) for node in files], None)
    assert asked.size == -(8 << 20) // 2 and asked.count == 8 and counted
    monkeypatch.setattr(windows_allocation, "allocated_bytes", lambda _path: None)
    assert hidden_space._small_files(files, None).size is None
    assert hidden_space._small_files([], None).size == 0


def replace_allocated(node: Node, allocated: int) -> Node:
    node.allocated = allocated
    return node


@windows_only
def test_only_a_whole_local_drive_can_be_explained(tmp_path, monkeypatch) -> None:
    from je_file_tree.core import windows_trash

    monkeypatch.setattr(windows_trash, "_volume", lambda _path: ("Q:\\", VOLUME))
    drive = Node("Q:\\", True)
    assert can_explain(drive, ledger()) and can_explain(drive, ledger(status="incomplete", unread=4))
    assert not can_explain(drive, None)
    assert not can_explain(drive, ledger(status="folder_only"))
    assert not can_explain(drive, ledger(status="incomplete", pending=1))  # stopped half-way
    assert not can_explain(drive, replace(ledger(), used=None))
    assert not can_explain(scan(tmp_path).root, ledger())


@windows_only
def test_real_volume_figures_of_the_temporary_drive(tmp_path) -> None:
    """Read-only: an NTFS drive reports its table and reserved space; any other file system stays unknown."""
    drive = os.path.splitdrive(tmp_path)[0] + "\\"
    for item in hidden_space._volume_items(drive):
        assert (item.size is None) == bool(item.problem) and (item.size is None or item.size >= 0)


def test_the_rest_is_reported_as_it_is() -> None:
    space = HiddenSpace(1000, 900, (SpaceItem(RESERVED, 150), SpaceItem(FILE_TABLE, None, UNAVAILABLE)))
    assert space.difference == 100 and space.known == 150 and space.rest == -50
    assert replace(space, outside=()).rest == 100
