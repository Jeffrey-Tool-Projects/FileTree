"""The persistent cache is advisory and must not revive old file-operation permissions."""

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
