"""Saved results: every entry comes back as it was scanned, and only what changed since is read again."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from dataclasses import replace

import pytest

from je_file_tree.core import last_result, reopen, windows_journal
from je_file_tree.core.last_result import LastResults, SavedResultError, capture
from je_file_tree.core.node import Node
from je_file_tree.core.reopen import catch_up
from je_file_tree.core.scanner import ScanCancelledError, ScanOptions, list_folders, scan
from je_file_tree.core.snapshot import Snapshot, seconds, stat_snapshot, unpack_snapshot
from je_file_tree.core.windows_journal import JournalGapError, JournalPoint, earlier_point, journal_point, still_held

OPTIONS = ScanOptions(workers=2)


def rows(root: Node, *, times: bool = True) -> list[tuple]:
    """Every entry with all it records, in the order of its path."""
    found = []
    for node in root.iter_nodes():
        found.append((node.path, node.is_dir, node.is_link, node.size, node.allocated, node.file_count, node.dir_count,
                      node.error, node.owner, node.accounting, type(node.children) is list and node.is_dir,
                      *((node.modified, node.snapshot) if times else ())))
    return sorted(found, key=lambda row: row[0])


def differences(first: Node, second: Node) -> list[tuple]:
    """Each recorded field of each entry that differs, with both values and what the disk says now."""
    found = []
    others = {node.path: node for node in second.iter_nodes()}
    for node in first.iter_nodes():
        other = others.pop(node.path, None)
        if other is None or node.snapshot == other.snapshot:
            continue
        now = stat_snapshot(node.path) if os.path.lexists(node.path) else other.snapshot
        for name in Snapshot.__dataclass_fields__:
            values = [getattr(unpack_snapshot(data), name) for data in (node.snapshot, other.snapshot, now)]
            if values[0] != values[1]:
                found.append((node.path, name, *values))
    return found


def make(folder, files: dict[str, int]) -> None:
    for name, size in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)


@pytest.fixture
def tree(tmp_path):
    top = tmp_path / "scanned"
    make(top, {"a/one.bin": 10, "a/two.txt": 5000, "a/deep/er/x.log": 70, "b/資料.txt": 300, "b/c/y.bin": 9000,
               "top.dat": 12, "untouched/keep.bin": 44})
    (top / "empty").mkdir()
    return top


@pytest.fixture
def store(tmp_path):
    return LastResults(tmp_path / "app" / "last-results")


def saved(store, top, options=OPTIONS, point=None):
    result = scan(top, options=options)
    assert store.write(capture(result, "scope", point))
    return result


class TestSaving:
    @pytest.mark.parametrize("options", [OPTIONS, replace(OPTIONS, file_times=True),
                                         replace(OPTIONS, count_hard_links=True), replace(OPTIONS, exclude=("b",)),
                                         replace(OPTIONS, windows_owners=True)])
    def test_every_entry_comes_back_as_it_was_scanned(self, tree, store, options):
        os.link(tree / "a" / "two.txt", tree / "b" / "other name.txt")
        result = saved(store, tree, options)
        head = store.head(str(tree), "scope")
        again = store.load(head)
        assert rows(again.root) == rows(result.root)
        assert again.errors == result.errors
        assert (again.hard_links is None) == (result.hard_links is None)
        assert head.entries == sum(1 for _ in result.root.iter_nodes())
        assert all(child.parent is node for node in again.root.iter_nodes() for child in node.children)

    def test_problems_come_back(self, tree, store):
        result = scan(tree, options=OPTIONS)
        folder = next(node for node in result.root.iter_nodes() if node.name == "deep")
        folder.error = "Access is denied"
        result.errors.append((folder.path, folder.error))
        store.write(capture(result, "scope", None))
        again = store.load(store.head(str(tree), "scope"))
        assert again.errors == [(str(tree / "a" / "deep"), "Access is denied")]
        assert [node.path for node in again.root.iter_nodes() if node.error] == [folder.path]

    def test_other_choices_or_folders_do_not_find_it(self, tree, store):
        saved(store, tree)
        assert store.head(str(tree), "other scope") is None
        assert store.head(str(tree / "a"), "scope") is None

    def test_only_the_latest_folders_are_kept(self, tmp_path, store, monkeypatch):
        monkeypatch.setattr(last_result, "KEEP", 2)
        for number in range(4):
            make(tmp_path / str(number), {"file": 1})
            saved(store, tmp_path / str(number))
            for path in store.files():
                os.utime(path, (path.stat().st_mtime - 10,) * 2)
        assert store.usage()[0] == 2
        assert store.head(str(tmp_path / "3"), "scope") and store.head(str(tmp_path / "2"), "scope")

    def test_clearing_removes_only_saved_results(self, tree, store):
        saved(store, tree)
        other = store.directory / "notes.result"
        other.write_text("mine", encoding="utf-8")
        store.clear()
        assert store.usage() == (0, 0) and other.exists()

    def test_a_result_over_the_limit_is_not_kept(self, tree, store, monkeypatch):
        saved(store, tree)
        monkeypatch.setattr(last_result, "MAX_FILE", 10)
        assert not store.write(capture(scan(tree, options=OPTIONS), "scope", None))
        assert store.usage() == (0, 0)

    def test_canceling_leaves_nothing_half_done(self, tree, store):
        stop = threading.Event()
        stop.set()
        result = saved(store, tree)
        assert capture(result, "scope", None, cancel=stop) is None
        with pytest.raises(ScanCancelledError):
            store.load(store.head(str(tree), "scope"), stop)


class TestDamagedFiles:
    def head_of(self, store):
        return store.files()[0]

    def test_a_changed_byte_is_noticed(self, tree, store):
        saved(store, tree)
        path = self.head_of(store)
        data = bytearray(path.read_bytes())
        data[-20] ^= 1
        path.write_bytes(data)
        with pytest.raises(SavedResultError):
            store.load(store.head(str(tree), "scope"))

    @pytest.mark.parametrize("data", [b"", b"FileTree result 1\n", b"FileTree result 1\n\xff\xff\xff\xff{}", b"other"])
    def test_other_files_are_not_opened(self, tree, store, data):
        saved(store, tree)
        self.head_of(store).write_bytes(data)
        assert store.head(str(tree), "scope") is None

    @pytest.mark.parametrize("name", ["..", "", "a/b", "."])
    def test_a_name_that_leads_elsewhere_is_refused(self, tree, store, name):
        taken = capture(scan(tree, options=OPTIONS), "scope", None)
        taken.names[2] = name
        store.write(taken)
        with pytest.raises(SavedResultError):
            store.load(store.head(str(tree), "scope"))

    def test_a_shape_that_does_not_add_up_is_refused(self, tree, store):
        for change in (1, -1):
            taken = capture(scan(tree, options=OPTIONS), "scope", None)
            taken.columns["children"][0] += change
            store.write(taken)
            with pytest.raises(SavedResultError):
                store.load(store.head(str(tree), "scope"))

    def test_lengths_beyond_the_limit_are_refused(self, tree, store):
        saved(store, tree)
        path = self.head_of(store)
        data = path.read_bytes()
        start = len(b"FileTree result 1\n") + 4
        length = int.from_bytes(data[start - 4:start], "little")
        head = json.loads(data[start:start + length])
        head["blocks"][0][1] = last_result.MAX_RAW + 1
        text = json.dumps(head).encode()
        path.write_bytes(data[:start - 4] + len(text).to_bytes(4, "little") + text + data[start + length:])
        assert store.head(str(tree), "scope") is None


def test_listing_many_folders_equals_scanning_each(tree):
    root = scan(tree, options=OPTIONS).root
    paths = [str(tree / "a"), str(tree / "b" / "c"), str(tree / "gone")]
    listed, errors = list_folders(root, [(path, frozenset()) for path in paths], OPTIONS)
    assert listed[2] is None and not errors
    for node, path in zip(listed[:2], paths, strict=False):
        assert rows(node) == rows(scan(path, options=OPTIONS).root)


@pytest.fixture
def journal(tmp_path):
    point = journal_point(str(tmp_path))
    if point is None:
        pytest.skip("needs a readable NTFS change journal")
    return point


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS change journal")
class TestCatchingUp:
    def reopened(self, store, tree, options=OPTIONS):
        head = store.head(str(tree), "scope")
        return catch_up(store.load(head), head.point, options)

    def check(self, store, tree, options=OPTIONS):
        caught = self.reopened(store, tree, options)
        assert caught is not None
        fresh = scan(tree, options=options).root
        assert differences(caught.result.root, fresh) == []
        assert rows(caught.result.root) == rows(fresh)
        return caught

    def save(self, store, tree, options=OPTIONS):
        point = journal_point(str(tree))
        saved(store, tree, options, point)

    def test_nothing_changed(self, tree, store, journal):
        self.save(store, tree)
        assert self.check(store, tree).folders == 0

    def test_only_the_changed_folder_is_read(self, tree, store, journal):
        self.save(store, tree)
        make(tree, {"b/c/y.bin": 20_000})
        assert self.check(store, tree).folders == 1

    def test_added_removed_renamed_and_moved_entries(self, tree, store, journal):
        self.save(store, tree)
        make(tree, {"new/inside/file.bin": 77, "top.dat": 1200})
        (tree / "a" / "one.bin").unlink()
        (tree / "a" / "two.txt").rename(tree / "b" / "moved.txt")
        (tree / "a" / "deep").rename(tree / "b" / "deeper")
        (tree / "empty").rmdir()
        (tree / "untouched").rename(tree / "renamed")
        self.check(store, tree)

    def test_a_folder_replaced_by_another_of_the_same_name(self, tree, store, journal):
        self.save(store, tree)
        (tree / "b" / "c" / "y.bin").unlink()
        (tree / "b" / "c").rmdir()
        make(tree, {"b/c/z.bin": 5})
        self.check(store, tree)

    @pytest.mark.parametrize("counted", [False, True])
    def test_other_names_of_a_file(self, tree, store, journal, tmp_path, counted):
        options = replace(OPTIONS, count_hard_links=counted)
        os.link(tree / "a" / "two.txt", tree / "b" / "same.txt")
        self.save(store, tree, options)
        with (tree / "a" / "two.txt").open("ab") as stream:
            stream.write(b"y" * 9000)  # recorded under one of its names only
        os.link(tree / "b" / "c" / "y.bin", tmp_path / "outside.bin")
        self.check(store, tree, options)

    def test_a_file_still_open_when_the_result_was_saved(self, tree, store, journal):
        with (tree / "top.dat").open("ab") as stream:
            stream.write(b"1")
            stream.flush()
            self.save(store, tree)
            stream.write(b"2" * 5000)
        self.check(store, tree)

    def test_too_many_changes_ask_for_a_full_scan(self, tree, store, journal, monkeypatch):
        monkeypatch.setattr(reopen, "_ALWAYS", 1)
        self.save(store, tree)
        make(tree, {"a/n": 1, "b/n": 1, "b/c/n": 1, "untouched/n": 1})
        assert self.reopened(store, tree) is None

    def test_a_journal_that_does_not_reach_back(self, tree, store, journal):
        for wrong in (replace(journal, position=-1), replace(journal, journal=journal.journal + 1),
                      replace(journal, volume="{0}"), replace(journal, position=journal.position + (1 << 40))):
            assert not still_held(str(tree), wrong)
            saved(store, tree, OPTIONS, wrong)
            assert self.reopened(store, tree) is None
        assert still_held(str(tree), journal)

    @pytest.mark.parametrize("times", [1, 2, 99])
    def test_the_oldest_records_leave_while_they_are_read(self, tree, store, journal, monkeypatch, times):
        """Reading from a place Windows no longer holds is refused by Windows itself; it once meant a full scan."""
        opened, original = [], windows_journal._Journal.__init__
        whole = windows_journal._Journal(str(tree))
        whole.close()
        if not whole.first:
            pytest.skip("this journal still holds its first record")
        self.save(store, tree)
        make(tree, {"b/c/y.bin": 20_000})
        now = journal_point(str(tree))

        def outdated(this, path):
            original(this, path)
            opened.append(this)
            if len(opened) <= times:
                this.first -= 8  # as if those records had left right after the journal was opened
        monkeypatch.setattr(windows_journal._Journal, "__init__", outdated)
        monkeypatch.setattr(windows_journal, "_EARLIER", 1 << 60)
        if times >= windows_journal._TRIES:
            assert self.reopened(store, tree) is None and len(opened) == windows_journal._TRIES
            return
        assert self.check(store, tree).folders == 1
        opened.clear()
        assert earlier_point(str(tree), now, 1) is not None and len(opened) == times + 1

    def test_the_folder_was_replaced(self, tree, store, journal, tmp_path):
        self.save(store, tree)
        tree.rename(tmp_path / "elsewhere")
        make(tree, {"other": 1})
        assert self.reopened(store, tree) is None

    def test_canceling(self, tree, store, journal):
        self.save(store, tree)
        head, stop = store.head(str(tree), "scope"), threading.Event()
        result = store.load(head)
        stop.set()
        with pytest.raises(ScanCancelledError):
            catch_up(result, head.point, OPTIONS, cancel=stop)

    def test_a_point_a_little_earlier(self, tree, journal):
        make(tree, {"later.bin": 1})
        now = journal_point(str(tree))
        earlier = earlier_point(str(tree), now, 1)
        assert earlier is not None and earlier.position <= now.position
        time.sleep(0.05)
        assert earlier_point(str(tree), now, 0).position == now.position
        assert earlier_point(str(tree), now, 10**9) is None


def test_broken_journal_records_are_not_guessed():
    whole = windows_journal._HEAD.pack(64, 2, 5, 6, 7, 8, 9).ljust(64, b"\0")
    assert list(windows_journal._parsed(bytes(8) + whole)) == [(5, 6, 7, 8, 9)]
    for broken in (whole[:40], whole[:4] + b"\3\0" + whole[6:], b"\xff\0\0\0" + whole[4:]):
        with pytest.raises(JournalGapError):
            list(windows_journal._parsed(bytes(8) + broken))


def test_without_a_journal_there_is_no_point(tmp_path, monkeypatch):
    monkeypatch.setattr(windows_journal.sys, "platform", "linux")
    assert journal_point(str(tmp_path)) is None
    assert not still_held(str(tmp_path), JournalPoint("v", 1, 1))


def test_a_recorded_time_reads_exactly_as_the_system_gives_it(tmp_path):
    """A refilled folder once differed from a scanned one by the last bit of its newest change."""
    path = tmp_path / "file"
    path.touch()
    for number in range(200):
        os.utime(path, ns=(0, 1_797_994_709_996_502_500 + number * 1_234_567_800))
        info = path.stat()
        assert seconds(info.st_mtime_ns) == info.st_mtime
