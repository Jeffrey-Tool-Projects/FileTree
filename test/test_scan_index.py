"""The persistent cache is advisory and must not revive old file-operation permissions."""

import os
import threading

from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core.duplicates import find_duplicates
from je_file_tree.core.media_cache import IndexedMediaCache, MediaCache
from je_file_tree.core.media_distribution import MediaReaders, media_distribution
from je_file_tree.core.scan_index import Changes, IndexConfig, Preview, open_index
from je_file_tree.core.scanner import scan
from je_file_tree.gui import index_options


def test_restart_delta_and_cancel(tmp_path):
    source = tmp_path / "data"
    source.mkdir()
    config = IndexConfig(tmp_path / "cache")
    for name in ("unchanged", "changed", "removed"):
        (source / name).write_bytes(b"original")
    stop = threading.Event()
    with open_index(config) as index:
        assert index.publish(scan(source).root, stop) is None and index.published
    (source / "removed").unlink()
    (source / "changed").write_bytes(b"replacement")
    (source / "added").touch()
    with open_index(config) as index:
        stop.set()
        assert index.publish(scan(source).root, stop) is None and not index.published
        assert index.preview(str(source)) == Preview(3, 24)
        stop.clear()
        assert index.publish(scan(source).root, stop) == Changes(1, 1, 1)
        assert index.publish(scan(source).root, stop, b"other options") is None
    assert b"unchanged" not in config.path.read_bytes()


def test_header_restart_and_corruption(tmp_path):
    config = IndexConfig(tmp_path / "index")
    source = tmp_path / "data"
    source.mkdir()
    path = source / "image.png"
    path.write_bytes(b"original")
    reads = []

    def picture(stream, *_args):
        reads.append(stream.read())
        return 80, 40

    def run():
        with open_index(config) as index:
            cache = IndexedMediaCache(index, MediaCache())
            readers = MediaReaders(picture, None, cache)
            return media_distribution(scan(source).root, readers, threading.Event()).cached

    assert not run() and run() == 1
    with open_index(config) as index, index.db:
        index.db.execute("UPDATE hints SET v=?", (b'[1,2,1e999,"",false]',))
    assert not run()
    path.write_bytes(b"changed")
    assert not run()
    assert reads == [b"original", b"original", b"changed"]
    config.path.write_bytes(b"corrupt")
    with open_index(config) as index:
        assert index is None


def test_cached_duplicate_group_requires_fresh_proofs(tmp_path):
    config = IndexConfig(tmp_path / "index")
    source = tmp_path / "data"
    source.mkdir()
    for number, data in enumerate((b"ab", b"ab", b"cd", b"ef")):
        (source / str(number)).write_bytes(data)

    def find():
        with open_index(config) as index:
            return find_duplicates(scan(source).root, min_size=1, index=index)

    assert find().files_read == 4
    result = find()
    assert result.files_read == 2 and len(result.groups[0].proofs) == 2
    with open_index(config) as index, index.db:
        index.db.execute("UPDATE hints SET v=?", (b"0" * 16,))
    result = find()
    assert result.files_read == 4 and result.extra == 2 and len(result.groups) == 1


def test_gui_opt_in_and_first_scan(qapp, window, tmp_path, monkeypatch):
    path = tmp_path / "cache"
    monkeypatch.setattr(index_options, "_path", lambda: path)
    assert index_options.configured_index(window) is None
    window.settings.setValue("index_enabled", "yes")
    window.settings.setValue("index_resume", "yes")
    folder = tmp_path / "source"
    folder.mkdir()
    window.start_scan(str(folder))
    _wait(qapp, lambda: window._worker is None)
    assert window.settings.value("index_root") == str(folder)
    assert window.results.outcome.indexed
    (folder / "file").touch()
    window.start_scan(str(folder))
    _wait(qapp, lambda: window._worker is None)
    assert window.results.outcome.index_changes == Changes(1, 0, 0)


def test_auto_readers_back_off_and_recover(monkeypatch):
    from je_file_tree.core import media_readers

    auto = media_readers.ReaderGovernor(4)
    monkeypatch.setattr(auto.cpu, "update", lambda: 4)
    monkeypatch.setattr(media_readers, "time", type("Clock", (), {"monotonic": lambda: 5.0}))
    for _ in range(48):
        auto.observe(4.5)
    assert auto.limit == 1
    for _ in range(48):
        auto.observe(4.99)
    assert auto.limit == 4
    monkeypatch.setattr(auto.cpu, "update", lambda: 2)
    assert auto.observe(4.99) == 2


def test_restart_large_files_with_distinct_prefix_or_tail(tmp_path):
    config = IndexConfig(tmp_path / "index")
    source = tmp_path / "data"
    source.mkdir()
    for number, tail in enumerate((b"x", b"x", b"y", b"z")):
        (source / str(number)).write_bytes((b"b" if number == 3 else b"a") * 65536 + tail)
    for expected in (7, 4):
        with open_index(config) as index:
            result = find_duplicates(scan(source).root, min_size=1, index=index)
            assert result.files_read == expected and result.extra == 65537


def test_index_rejects_shared_main_or_journal_files(tmp_path):
    path = tmp_path / "index.sqlite"
    original = tmp_path / "other.sqlite"
    with open_index(IndexConfig(original)) as index:
        assert index is not None
    before = original.read_bytes()
    for suffix in ("", "-journal", "-shm", "-wal"):
        shared = tmp_path / (path.name + suffix)
        shared.hardlink_to(original)
        with open_index(IndexConfig(path)) as index:
            assert index is None
        shared.unlink()
        assert original.read_bytes() == before


def test_index_rejects_junction_for_writes_and_reset(window, tmp_path, monkeypatch):
    from pathlib import Path
    import stat
    from types import SimpleNamespace

    from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton

    folder = tmp_path / "analysis-v1"
    folder.mkdir()
    path = folder / "index.sqlite"
    with open_index(IndexConfig(path)) as index:
        assert index is not None
    before = path.read_bytes()
    original = Path.lstat

    def junction(candidate):
        if candidate == folder:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(candidate)

    monkeypatch.setattr(Path, "lstat", junction)
    with open_index(IndexConfig(path)) as index:
        assert index is None

    def clear(dialog):
        next(b for b in dialog.findChildren(QPushButton) if b.text() == index_options.tr("index_clear")).click()
        return QDialog.Rejected

    warnings = []
    monkeypatch.setattr(index_options, "_path", lambda: path)
    monkeypatch.setattr(QDialog, "exec", clear)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    index_options.configure_index(window)
    assert warnings and path.read_bytes() == before


def test_bulk_header_hints_still_require_a_verified_check(tmp_path, monkeypatch):
    """A cache hit is shown only after its no-follow identity check (U-20261217-81 replaced the open)."""
    from je_file_tree.core import media_distribution as media

    folder = tmp_path / "photos"
    folder.mkdir()
    for number in range(280):
        (folder / f"{number}.png").write_bytes(b"original")
    root = scan(folder).root
    config = IndexConfig(tmp_path / "cache")
    cancel = threading.Event()
    queries = []

    def measure():
        with open_index(config) as index:
            index.db.set_trace_callback(lambda sql: queries.append(sql) if sql.startswith("SELECT") else None)
            cache = IndexedMediaCache(index, MediaCache())
            return media_distribution(root, MediaReaders(lambda *_: (7, 9), None, cache), cancel)

    assert measure().cached == 0
    assert len(queries) <= 3
    queries.clear()
    (folder / "1.png").write_bytes(b"changed")
    original = media.stat_snapshot

    def deny_one(path):
        if os.path.basename(path) == "2.png":
            raise PermissionError
        return original(path)

    monkeypatch.setattr(media, "stat_snapshot", deny_one)
    result = measure()
    assert result.cached == 278
    assert len(queries) <= 3
    assert {entry.node.name: entry.issue for entry in result.entries if entry.issue} == {
        "1.png": media.Issue.CHANGED, "2.png": media.Issue.DENIED,
    }


def test_cached_batch_preserves_aliases_and_cancel(tmp_path, monkeypatch):
    import os

    from je_file_tree.core import media_distribution as media

    folder = tmp_path / "photos"
    folder.mkdir()
    path = folder / "x.png"
    path.write_bytes(b"file")
    os.link(path, folder / "y.png")
    for i in range(48):
        (folder / f"{i}.png").write_bytes(b"file")
    root = scan(folder).root
    stop = threading.Event()
    readers = MediaReaders(lambda *_: (3, 4), None, MediaCache())
    first = media_distribution(root, readers, stop)
    second = media_distribution(root, readers, stop)
    assert first.links == second.links == 1 and second.cached == 49
    assert first.entries == second.entries
    original = media.stat_snapshot
    starts = []

    def cancel_on_check(path):
        starts.append(path)
        stop.set()
        return original(path)

    monkeypatch.setattr(media, "stat_snapshot", cancel_on_check)
    assert media_distribution(root, readers, stop) is None
    assert len(starts) <= readers.workers, "a stop ends the cached checks at once"


def test_cached_batch_refuses_change_during_validation(tmp_path, monkeypatch):
    from je_file_tree.core import media_distribution as media
    from je_file_tree.core.media_distribution import Issue

    path = tmp_path / "item.png"
    path.write_bytes(b"first")
    root = scan(tmp_path).root
    cache = MediaCache()
    stop = threading.Event()
    readers = MediaReaders(lambda *_: (3, 4), None, cache)
    assert media_distribution(root, readers, stop).read == 1
    original = media.stat_snapshot

    def changed_since_scan(name):
        return b"\0" * len(original(name))

    monkeypatch.setattr(media, "stat_snapshot", changed_since_scan)
    result = media_distribution(root, readers, stop)
    assert result.entries[0].issue == Issue.CHANGED and not result.cached


def test_prefetched_hint_cannot_follow_replaced_node(tmp_path, monkeypatch):
    from je_file_tree.core.media_distribution import Issue

    path = tmp_path / "replaced.png"
    path.write_bytes(b"first")
    root = scan(tmp_path).root
    cache = MediaCache()
    stop = threading.Event()
    readers = MediaReaders(lambda *_: (3, 4), None, cache)
    assert media_distribution(root, readers, stop).read == 1
    original = cache.hints_for

    def replace_during_lookup(keys):
        headers = original(keys)
        path.write_bytes(b"replacement")
        root.children[0].snapshot = scan(tmp_path).root.children[0].snapshot
        return headers

    monkeypatch.setattr(cache, "hints_for", replace_during_lookup)
    result = media_distribution(root, readers, stop)
    assert result.entries[0].issue == Issue.CHANGED and not result.cached


def test_refresh_after_last_descriptor_check_cannot_seed_a_new_media_identity(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from je_file_tree.core import media_distribution as media

    folder = tmp_path / "photos"
    folder.mkdir()
    path = folder / "sample.png"
    path.write_bytes(b"before")
    root = scan(folder).root
    memory = MediaCache()
    original = media.verified_descriptor

    @contextmanager
    def refresh_on_close(node):
        with original(node) as descriptor:
            yield descriptor
        path.write_bytes(b"after refresh")
        node.snapshot = scan(folder).root.children[0].snapshot

    monkeypatch.setattr(media, "verified_descriptor", refresh_on_close)
    config = IndexConfig(tmp_path / "cache")
    stop = threading.Event()
    with open_index(config) as index:
        cache = IndexedMediaCache(index, memory)
        readers = MediaReaders(lambda *_: (12, 34), None, cache)
        result = media_distribution(root, readers, stop)
    fresh = scan(folder).root
    with open_index(config) as index:
        persisted = IndexedMediaCache(index, MediaCache())
        assert persisted.lookup(fresh.children[0], readers.version) is None
    assert memory.lookup(fresh.children[0], readers.version) is None
    assert result.entries[0].issue == media.Issue.CHANGED and result.cached == 0


def test_refresh_during_cache_write_does_not_rebind_result(tmp_path, monkeypatch):
    from je_file_tree.core.media_distribution import Issue

    path = tmp_path / "sample.png"
    path.write_bytes(b"first")
    root = scan(tmp_path).root
    memory = MediaCache()
    readers = MediaReaders(lambda *_: (12, 34), None, memory)
    store = memory.store_key

    def refresh(key, header, *, persist):
        path.write_bytes(b"new picture")
        root.children[0].snapshot = scan(tmp_path).root.children[0].snapshot
        store(key, header, persist=persist)

    monkeypatch.setattr(memory, "store_key", refresh)
    result = media_distribution(root, readers, threading.Event())
    assert memory.lookup(root.children[0], readers.version) is None
    assert result.entries[0].issue == Issue.CHANGED and not result.sizes


def test_same_header_values_decode_once_but_verify_every_source(tmp_path, monkeypatch):
    folder = tmp_path / "photos"
    folder.mkdir()
    for number in range(12):
        (folder / f"{number}.png").write_bytes(b"same")
    root = scan(folder).root
    config = IndexConfig(tmp_path / "cache")
    stop = threading.Event()
    calls = []
    with open_index(config) as index:
        readers = MediaReaders(lambda *_: (12, 34), None, IndexedMediaCache(index, MediaCache()))
        first = media_distribution(root, readers, stop)
    with open_index(config) as index:
        cache = IndexedMediaCache(index, MediaCache())
        decode = cache._decode
        monkeypatch.setattr(cache, "_decode", lambda raw: calls.append(raw) or decode(raw))
        second = media_distribution(root, MediaReaders(lambda *_: (9, 9), None, cache), stop)
    assert first == second and second.cached == 12 and len(calls) == 1
