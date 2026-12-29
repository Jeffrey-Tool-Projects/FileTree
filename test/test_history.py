"""Scan history stays compatible, bounded, cancellable and separate from recorded source paths."""

import json
import os
import threading
from pathlib import Path

import pytest

from je_file_tree.core import compare as comparison, history
from je_file_tree.core.compare import load_saved
from je_file_tree.core.history import HistoryCancelledError, ScanHistory, load_history, root_key
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import ScanOptions, scan


def test_saved_history_is_compatible_and_records_incomplete_coverage(sample_tree, tmp_path):
    store = ScanHistory(tmp_path / "history")
    root = scan(sample_tree).root
    first = store.save(root)
    assert first.size == 1000 and not first.incomplete
    assert first.path.parent.name == root_key(str(sample_tree))
    saved = load_history(first)
    assert load_saved(first.path) == saved
    assert saved.source.path == os.path.realpath(first.path)
    assert os.path.samestat(saved.source.info, first.path.stat())
    partial = scan(sample_tree, options=ScanOptions(exclude=("code",))).root
    second = store.save(partial)
    assert second.incomplete
    saved = load_history(second)
    assert saved.partial and load_saved(second.path) == saved
    read = store.read(str(sample_tree), limit=1)
    assert read.count == 2 and read.entries == [second] and read.invalid == 0


def test_history_cannot_hide_a_recorded_error_with_a_complete_header(tmp_path, sample_tree):
    store = ScanHistory(tmp_path / "history")
    partial = scan(sample_tree, options=ScanOptions(exclude=("code",))).root
    entry = store.save(partial)
    header, rest = entry.path.read_text(encoding="utf-8").split("\n", 1)
    entry.path.write_text(header.replace('"incomplete": true', '"incomplete": false') + "\n" + rest,
                          encoding="utf-8", newline="")
    refreshed = store.read(str(sample_tree)).entries[0]
    assert not refreshed.incomplete
    assert load_saved(entry.path).partial and load_history(refreshed).partial


def test_global_retention_drops_oldest_metadata_across_roots_and_preserves_foreign_files(tmp_path):
    roots = []
    for name in ("first", "second", "third"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "user-file").write_bytes(b"preserve")
        roots.append(scan(folder).root)
    store = ScanHistory(tmp_path / "history")
    first = store.save(roots[0])
    second = store.save(roots[1])
    foreign = first.path.parent / "notes.json"
    foreign.write_text("preserve", encoding="utf-8")
    malformed = first.path.parent / ("scan-" + "0" * 20 + "-" + "0" * 32 + ".json")
    malformed.write_text('{"not-owned":true}', encoding="utf-8")
    store.max_bytes = first.disk_bytes + second.disk_bytes + 10
    third = store.save(roots[2])
    assert not first.path.exists() and second.path.exists() and third.path.exists()
    assert sum(entry.disk_bytes for entry in store._entries(None)[0]) <= store.max_bytes
    assert foreign.read_text(encoding="utf-8") == "preserve" and malformed.exists()
    assert store.read(roots[0].path).invalid == 1
    assert all((Path(root.path) / "user-file").read_bytes() == b"preserve" for root in roots)


def test_oversized_and_canceled_writes_keep_prior_complete_history(sample_tree, tmp_path, monkeypatch):
    store = ScanHistory(tmp_path / "history")
    root = scan(sample_tree).root
    first = store.save(root)
    store.max_bytes = 10
    with pytest.raises(ValueError, match="byte limit"):
        store.save(root)
    store.max_bytes = history.DEFAULT_LIMIT
    cancel = threading.Event()
    original = history._folder_json

    def stopped(tree, depth):
        for chunk in original(tree, depth):
            cancel.set()
            yield chunk

    monkeypatch.setattr(history, "_folder_json", stopped)
    with pytest.raises(HistoryCancelledError):
        store.save(root, cancel=cancel)
    assert store.read(root.path).entries == [first]
    assert not list(first.path.parent.glob(".file-tree-*"))


@pytest.mark.parametrize("native", ["0", "1"])
def test_surrogate_names_round_trip_with_exact_byte_limit(tmp_path, monkeypatch, native):
    monkeypatch.setenv("FILE_TREE_NATIVE_TREE", native)
    root = Node(str(tmp_path / "source\udcff"), True, children=[])
    root.children.append(Node("sub\udcfe", True, parent=root))
    store = ScanHistory(tmp_path / "history")
    entry = store.save(root)
    saved = load_history(entry)
    assert saved.root == root.name and saved.folders["sub\udcfe"].path == "sub\udcfe"
    store.max_bytes = entry.disk_bytes - 1
    with pytest.raises(ValueError, match="byte limit"):
        store.save(root)
    assert store.read(root.name).entries == [entry]


def test_backslash_names_round_trip_where_backslash_is_not_a_separator(tmp_path, monkeypatch):
    root = Node(str(tmp_path / "source"), True, children=[])
    root.children.append(Node("dev-disk-by\\x2duuid", True, parent=root))
    entry = ScanHistory(tmp_path / "history").save(root)
    if os.name == "nt":
        with pytest.raises(ValueError, match="folder name"):
            load_history(entry)
    else:
        assert "dev-disk-by\\x2duuid" in load_history(entry).folders
        assert load_history(entry) == load_saved(entry.path)


def test_latest_and_retained_history_use_instants_across_offsets(tmp_path):
    root = Node(str(tmp_path / "source"), True)
    store = ScanHistory(tmp_path / "history")
    entries = []
    for stamp in ("2026-01-01T10:00:00+02:00", "2026-01-01T09:00:00+00:00"):
        entry = store.save(root)
        body = entry.path.read_text(encoding="utf-8")
        entry.path.write_text(body.replace(entry.saved, stamp, 1), encoding="utf-8", newline="")
        entries.append(entry)
    assert store.read(root.name, limit=1).entries[0].path == entries[1].path
    store.max_bytes = entries[0].disk_bytes * 2
    store.save(root)
    assert not entries[0].path.exists() and entries[1].path.exists()


def test_deep_history_load_is_iterative_and_matches_nested_folder_sizes(tmp_path):
    root = Node(str(tmp_path / "source"), True, size=7, children=[])
    current = root
    for number in range(1200):
        child = Node(str(number), True, size=7, parent=current, children=[])
        current.children.append(child)
        current = child
    store = ScanHistory(tmp_path / "history")
    entry = store.save(root)
    saved = load_history(entry)
    assert len(saved.folders) == 1201 and saved.size == 7
    assert saved.folders[folder_key_for_test(current)].size == 7


@pytest.fixture
def nested_history(tmp_path):
    root = current = Node(str(tmp_path / "source"), True, size=7, children=[])
    for name in ("pictures", "archive", "Album", "unreadable"):
        child = Node(name, True, size=7, parent=current, children=[])
        current.children.append(child)
        current = child
    current.error = "Access denied"
    return ScanHistory(tmp_path / "history").save(root)


@pytest.mark.parametrize("reader", [load_saved, load_history])
def test_unknown_totals_share_the_indexed_ancestor_keys(nested_history, reader):
    saved = reader(nested_history.path if reader is load_saved else nested_history)
    indexed = {key: key for key in saved.folders}
    assert saved.partial and saved._unknown == indexed.keys()
    for key in saved._unknown:
        assert not saved.knows(key)
        assert key is indexed[key]
    assert saved.folders["pictures/archive"].path is indexed["pictures/archive"]
    assert saved.knows("pictures/archive/other")


@pytest.mark.parametrize(("reader", "error"), [(load_saved, comparison.ComparisonCancelledError),
                                               (load_history, HistoryCancelledError)])
def test_cancel_while_marking_unknown_totals(nested_history, reader, error, monkeypatch):
    cancel = threading.Event()
    parent_key = comparison._parent_key
    visited = []

    def stop_at_first_parent(*args):
        visited.append(args[0])
        cancel.set()
        return parent_key(*args)

    monkeypatch.setattr(comparison, "_parent_key", stop_at_first_parent)
    with pytest.raises(error):
        reader(nested_history.path if reader is load_saved else nested_history, cancel=cancel)
    assert len(visited) == 1


def folder_key_for_test(node):
    parts = []
    while node.parent is not None:
        parts.append(node.name)
        node = node.parent
    return "/".join(reversed(parts))


def test_changed_truncated_and_canceled_history_is_refused(sample_tree, tmp_path):
    store = ScanHistory(tmp_path / "history")
    entry = store.save(scan(sample_tree).root)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(HistoryCancelledError):
        load_history(entry, cancel=cancel)
    content = entry.path.read_text(encoding="utf-8")
    entry.path.write_text(content[:-2], encoding="utf-8")
    refreshed = store.read(str(sample_tree)).entries[0]
    with pytest.raises(ValueError, match="Truncated"):
        load_history(refreshed)
    with pytest.raises(ValueError, match="changed"):
        load_history(entry)


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlink fixture")
def test_alias_history_root_and_bucket_cannot_write_or_trigger_retention(sample_tree, tmp_path):
    external = tmp_path / "external"
    external.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(external, target_is_directory=True)
    with pytest.raises(OSError, match="link"):
        ScanHistory(alias).save(scan(sample_tree).root)
    store = ScanHistory(tmp_path / "history")
    store.directory.mkdir()
    bucket = store.directory / root_key(str(sample_tree))
    bucket.symlink_to(external, target_is_directory=True)
    with pytest.raises(OSError, match="link"):
        store.save(scan(sample_tree).root)
    assert list(external.iterdir()) == []


def test_history_does_not_open_or_stat_scanned_source_files(sample_tree, tmp_path, monkeypatch):
    tree = scan(sample_tree).root
    original = os.open

    def metadata_only(path, *args, **kwargs):
        assert not Path(path).is_relative_to(sample_tree)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", metadata_only)
    entry = ScanHistory(tmp_path / "history").save(tree)
    assert load_history(entry).size == 1000
    document = json.loads(entry.path.read_text(encoding="utf-8"))
    assert document["history"]["root"] == str(sample_tree)


@pytest.mark.skipif(os.name != "nt", reason="Native Windows directory sharing")
def test_native_windows_retention_pins_directory_against_rename(tmp_path):
    directory = tmp_path / "owned"
    directory.mkdir()
    with history._pinned_directory(directory), pytest.raises(PermissionError):
        directory.rename(tmp_path / "renamed")
    directory.rename(tmp_path / "renamed")
    assert (tmp_path / "renamed").is_dir()


@pytest.mark.skipif(os.name != "posix", reason="POSIX descriptor-relative retention")
def test_retention_uses_anchored_bucket_when_path_is_replaced(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    root = scan(source).root
    store = ScanHistory(tmp_path / "history")
    first = store.save(root)
    store.max_bytes = first.disk_bytes + 10
    original, relocated = os.unlink, store.directory / "relocated-owned-bucket"
    swapped = []

    def replace_parent(name, *, dir_fd=None):
        if dir_fd is not None and not swapped:
            first.path.parent.rename(relocated)
            first.path.parent.mkdir()
            (first.path.parent / first.path.name).write_text("foreign; preserve", encoding="utf-8")
            swapped.append(True)
        return original(name, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", replace_parent)
    with pytest.raises(FileNotFoundError):
        store.save(root)  # new entry moved away with the bucket; error stays visible
    assert swapped == [True]
    assert first.path.read_text(encoding="utf-8") == "foreign; preserve"
    assert not (relocated / first.path.name).exists()


def test_saves_on_one_clock_tick_are_still_strictly_ordered(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time_ns", lambda: 1_797_442_584_982_045_000)  # a coarse clock stands still
    root = Node(str(tmp_path / "source"), True, children=[])
    store = ScanHistory(tmp_path / "history")
    first, second = store.save(root), store.save(root)
    assert first.saved == "2026-12-16T17:36:24.982045+00:00"
    assert second.saved > first.saved and second.path.name > first.path.name
    assert store.read(root.name).entries == [first, second]
