"""Real Windows reads after a long-path scan, including revalidation of changed files."""

import json
from pathlib import Path
import sys
import threading
import zipfile

import pytest

from test_problem_files import shortcut
from test_scan_paths import _PREFIX, _find, long_tree as long_tree  # noqa: PLC0414 - shared fixture
from je_file_tree import cli
from je_file_tree.core import programs, reopen, windows_watch
from je_file_tree.core.archives import opened, read_archive
from je_file_tree.core.capacity import capacity_ledger
from je_file_tree.core.change_watch import captured_scope, check_folder
from je_file_tree.core.content_search import search_contents
from je_file_tree.core.duplicates import _Reader, find_duplicates, hash_unchanged
from je_file_tree.core.live_compare import compare_folders, verify_pair
from je_file_tree.core.media_cache import MediaCache
from je_file_tree.core.media_distribution import Issue, MediaReaders, media_distribution
from je_file_tree.core.preview import read_preview
from je_file_tree.core.problem_files import DEAD_LINK, LONG_PATH, problem_files, target_exists
from je_file_tree.core.scanner import ScanOptions, list_folders, scan

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows filesystem calls")


def _extended(path):
    return Path(_PREFIX + str(path))


def _pair(work):
    paths = [work / name / "summary.txt" for name in ("build", "deploy")]
    for file in paths:
        full = _extended(file)
        full.parent.mkdir()
        full.write_text("FileTree\n測試產物", encoding="utf-8")
    return paths


@pytest.mark.parametrize("file_times", [False, True])
def test_search_preview_zip_and_exact_duplicate_proofs_survive_deep_paths(long_tree, file_times):
    _, work, _ = long_tree
    paths = _pair(work)
    with zipfile.ZipFile(_extended(work / "package.zip"), "w") as archive:
        archive.writestr("lib/readme.txt", b"sample")
    root = scan(work, options=ScanOptions(file_times=file_times)).root
    first, second = (_find(root, name) for name in ("build", "deploy"))
    nodes = [first.children[0], second.children[0]]
    found = search_contents(nodes, "測試產物")
    assert found.files == nodes and found.read == 2 and not found.unreadable
    assert read_preview(nodes[0], {}).text == "FileTree\n測試產物"
    listing = read_archive(_find(root, "package.zip"))
    assert listing.size == 6 and listing.files == 1 and not listing.rejected

    copies = find_duplicates(root, min_size=1)
    assert not copies.skipped and len(copies.groups) == 1
    group = copies.groups[0]
    assert set(group.proofs) == set(nodes) and group.digest == hash_unchanged(nodes[0])
    assert {node.path for node in group.files} == set(map(str, paths))
    row, = compare_folders(first, second).rows
    assert verify_pair(row).state == "identical"

    old = _extended(paths[0])
    new = old.with_suffix(".new")
    new.write_bytes(old.read_bytes())
    new.replace(old)  # Same contents and size, different identity: never reuse the old proof.
    assert hash_unchanged(nodes[0]) is None and verify_pair(row).state == "unavailable"
    assert search_contents(nodes, "FileTree").unreadable == 1
    assert not find_duplicates(root, min_size=1).groups
    with pytest.raises(OSError):
        read_preview(nodes[0], {})


def test_changed_scan_record_during_read_is_rejected(long_tree, monkeypatch):
    _, work, _ = long_tree
    node = _find(scan(work).root, "pyproject.toml")
    original = node.name
    with pytest.raises(OSError), opened(node) as stream:
        assert stream.read() == b"pkg"
        node.name = "not-the-recorded-name"
    node.name = original

    read = _Reader._read_into

    def change_name(*args):
        count = read(*args)
        node.name = "not-the-recorded-name"
        return count

    monkeypatch.setattr(_Reader, "_read_into", change_name)
    assert hash_unchanged(node) is None


def test_cli_outputs_use_original_names_and_real_content_results(long_tree, capsys):
    _, work, _ = long_tree
    paths = set(map(str, _pair(work)))
    for action, args in (("search", ["--name", "*.txt", "--contains", "FileTree"]),
                         ("duplicates", ["--min-size", "1"])):
        status = cli.main([action, str(work), *args])
        out = capsys.readouterr()
        summary, detail = map(json.loads, out.out.splitlines())
        assert status == cli.OK and not out.err and not summary["partial"] and detail["complete"]
        assert summary["root"] == str(work)
        if action == "search":
            assert detail["count"] == 2 and detail["contents"]["unreadable"] == 0
            assert {match["path"] for match in detail["matches"]} == paths
        else:
            assert detail["groups"] == 1 and detail["unreadable_files"] == 0
            assert set(detail["entries"][0]["paths"]) == paths


def test_utf16_path_warning_and_shortcuts_distinguish_missing_and_changed(long_tree):
    ordinary, work, _ = long_tree
    target = next(n for n in scan(ordinary).root.iter_nodes() if n.name.endswith(".txt"))
    assert target_exists(target.path)
    present = _extended(work / "present.lnk")
    present.write_bytes(shortcut(target.path))
    gone = str(work / "gone.txt")
    _extended(work / "missing.lnk").write_bytes(shortcut(gone))
    root = scan(ordinary).root
    issues = problem_files(root)
    assert not issues.unknown_links
    assert [(r.node.name, r.target) for r in issues.rows if DEAD_LINK in r.kinds] == [("missing.lnk", gone)]
    assert any(r.node.path == target.path and LONG_PATH in r.kinds for r in issues.rows)
    present.write_bytes(shortcut(gone))
    inspected = problem_files(root)
    assert inspected.unknown_links == inspected.counts[DEAD_LINK] == 1


def test_capacity_identity_and_directory_notifications_relist_the_recorded_parent(long_tree):
    _, work, output = long_tree
    root = scan(work).root
    ledger = capacity_ledger(root)
    assert ledger.status == "folder_only" and ledger.total and ledger.unaccounted is None
    assert reopen._same_folder(root)

    cancel = threading.Event()
    scope = captured_scope(root, cancel)
    for folder in scope.folders:
        assert not folder.path.startswith(_PREFIX)
        check_folder(folder)
    batches = []

    def ready(backend):
        assert backend == "directory_changes"
        _extended(output / "new.txt").write_bytes(b"created")

    def changed(batch):
        batches.append(batch)
        cancel.set()

    timeout = threading.Timer(10, cancel.set)
    timeout.start()
    try:
        windows_watch._watch_notifications(windows_watch._apis(), scope.folders, changed, cancel, ready)
    finally:
        timeout.cancel()
        timeout.join()
    change, = batches
    assert not change.full and change.folders == (str(output),)
    refreshed, errors = list_folders(root, [(change.folders[0], frozenset())], ScanOptions())
    assert not errors and refreshed[0].path == str(output) and refreshed[0].size == 167


def test_media_cache_rechecks_same_file_and_refuses_changed_content(long_tree):
    _, work, _ = long_tree
    path = _extended(work / "sample.png")
    path.write_bytes(b"test data")
    calls = []

    def picture(stream, _size, _suffix, _cancel):
        calls.append(stream.read())
        return 32, 16

    readers = MediaReaders(picture, None, MediaCache(2))
    root, cancel = scan(work).root, threading.Event()
    first = media_distribution(root, readers, cancel)
    cached = media_distribution(root, readers, cancel)
    assert first.read == cached.cached == 1 and calls == [b"test data"]
    path.write_bytes(b"replaced")
    assert media_distribution(root, readers, cancel).entries[0].issue == Issue.CHANGED


def test_program_measurement_and_manifest_guard_match_the_scanned_files(long_tree):
    ordinary, work, _ = long_tree
    for location in ordinary, work:
        measured = programs.measure_folder(str(location))
        root = scan(location).root
        assert measured.complete and measured.size == root.size and measured.files == root.file_count
    source = work / "pyproject.toml"
    record = programs._manifest_node(str(source))
    assert record.path == str(source) and programs._manifest_text(record) == "pkg"
    _extended(source).write_text("replacement", encoding="utf-8")
    with pytest.raises(OSError):
        programs._manifest_text(record)


def test_window_refresh_checks_the_long_folder_before_and_after_reading(qapp, long_tree):
    from je_file_tree.gui.folder_refresh import ListingWorker  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import wait_for  # noqa: PLC0415

    _, work, output = long_tree
    root = scan(work).root
    destination = _find(root, output.name)
    _extended(output / "added.txt").write_bytes(b"added")

    def list_again(expected):
        worker = ListingWorker(((str(output), frozenset()),), ScanOptions())
        worker.expected = (expected,)
        results, failures = [], []
        worker.succeeded.connect(results.append)
        worker.failed.connect(failures.append)
        worker.start()
        wait_for(worker)
        qapp.processEvents()
        assert not failures and len(results) == 1
        return results[0]

    refreshed, = list_again(destination.snapshot)
    assert refreshed.root.size == 165 and refreshed.root.path == str(output)
    assert list_again(root.snapshot) == ()  # same disk, wrong identity


def test_background_reader_writes_the_ordinary_root_to_its_local_history(qapp, long_tree, tmp_path, monkeypatch):
    from je_file_tree.core.history import ScanHistory  # noqa: PLC0415
    from je_file_tree.gui.background_worker import ScheduledWorker  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import wait_for  # noqa: PLC0415

    _, work, _ = long_tree
    monkeypatch.setattr("je_file_tree.gui.background_worker.journal_folder", lambda: tmp_path / "operation-log")
    store = ScanHistory(tmp_path / "test-history")
    reader = ScheduledWorker(str(work), ScanOptions(), store, qapp)
    reader.start()
    wait_for(reader)
    assert reader.state == "complete" and reader.result.root.path == str(work)
    entry, = store.read(str(work)).entries
    assert entry.root == str(work) and entry.size == 326 and not entry.incomplete
