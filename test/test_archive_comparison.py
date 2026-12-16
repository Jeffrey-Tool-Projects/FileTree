"""ZIP comparison uses verified member streams without extraction or removal authority."""

import os
import threading
import zipfile

import pytest

from je_file_tree.core import archive_comparison as comparison
from je_file_tree.core.scanner import scan
from je_file_tree.core.similar_photos import PhotoSearchCancelledError
from je_file_tree.gui.duplicates_panel import DuplicatesPanel
from test_duplicate_expansion import _search
from test_dupe_next import assert_review_only


def _zip(path, entries, compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        for name, data in entries:
            archive.writestr(name, data)


def _compare(root):
    return comparison.match_archives(root, 1, threading.Event(), lambda *_: None)


def test_repacked_archives_are_only_candidates(tmp_path, qapp):
    entries = [("folder/a", b"abc"), ("b", b"def")]
    _zip(tmp_path / "first.zip", entries)
    _zip(tmp_path / "second.ZIP", reversed(entries), zipfile.ZIP_DEFLATED)
    _zip(tmp_path / "different.zip", [("folder/a", b"abc"), ("b", b"xyz")])
    _zip(tmp_path / "renamed.zip", [("folder/a", b"abc"), ("c", b"def")])
    _zip(tmp_path / "unsafe.zip", [*entries, ("../escape", b"x")])
    (tmp_path / "bad.zip").write_bytes(b"not a zip")
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        assert panel.kind.findData("archives") >= 0
        _search(panel, "archives", qapp)
        assert panel._photos.files_read == 4 and panel._photos.skipped == 2
        group, = panel._photos.groups
        assert {n.name for n in group.files} == {"first.zip", "second.ZIP"}
        assert not (tmp_path / "folder").exists()
        panel.view.setCurrentIndex(panel.model.index(0, 0, panel.model.index(0, 0)))
        assert panel.compare.isEnabled() and panel.distance.isHidden()
        assert_review_only(panel)
    finally:
        panel.stop(wait=True)
        panel.close()


def test_zip_changed_conflicted_and_oversized_are_skipped(tmp_path, monkeypatch):
    for name in ("a", "b", "changed"):
        _zip(tmp_path / f"{name}.zip", [("data", b"abc")])
    _zip(tmp_path / "large.zip", [("a", b"xx"), ("b", b"yy")])
    _zip(tmp_path / "collision.zip", [("a", b"x"), ("a/b", b"y")])
    _zip(tmp_path / "empty.zip", [])
    root = scan(tmp_path).root
    (tmp_path / "changed.zip").write_bytes(b"new")
    monkeypatch.setattr(comparison, "MAX_EXPANDED", 3)
    result = _compare(root)
    assert result.skipped == 4 and result.files_read == 2
    assert len(result.groups) == 1


def test_zip_cancel_and_aliases(tmp_path):
    _zip(tmp_path / "a.zip", [("a", b"abc")])
    os.link(tmp_path / "a.zip", tmp_path / "b.zip")
    root = scan(tmp_path).root
    assert not _compare(root).groups
    cancel = threading.Event()
    with pytest.raises(PhotoSearchCancelledError):
        comparison.match_archives(root, 1, cancel, lambda *_: cancel.set())


def test_bad_crc_links_and_unsupported_compression_are_skipped(tmp_path):
    path = tmp_path / "crc.zip"
    _zip(path, [("data", b"unique content")])
    path.write_bytes(path.read_bytes().replace(b"unique content", b"broken content"))
    link = zipfile.ZipInfo("link")
    link.create_system = 3
    link.external_attr = 0o120777 << 16
    _zip(tmp_path / "link.zip", [(link, b"target")])
    _zip(tmp_path / "unsupported.zip", [("file", b"bytes")], zipfile.ZIP_BZIP2)
    result = _compare(scan(tmp_path).root)
    assert result.skipped == 3 and not result.files_read and not result.groups


def test_cancel_during_member_read(tmp_path, monkeypatch):
    _zip(tmp_path / "large.zip", [("data", bytes(500_000))], zipfile.ZIP_DEFLATED)
    root = scan(tmp_path).root
    cancel = threading.Event()
    read = zipfile.ZipExtFile.read

    def stop(stream, size):
        data = read(stream, size)
        cancel.set()
        return data

    monkeypatch.setattr(zipfile.ZipExtFile, "read", stop)
    with pytest.raises(PhotoSearchCancelledError):
        comparison.match_archives(root, 1, cancel, lambda *_: pytest.fail("Partial result"))
