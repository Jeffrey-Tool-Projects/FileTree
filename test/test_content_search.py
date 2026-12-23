"""Searching inside files reads only unchanged local text, says what it left out and changes nothing."""

import locale
import os
import threading
from types import SimpleNamespace

import pytest

from je_file_tree.core import archives, content_search
from je_file_tree.core.content_search import search_contents
from je_file_tree.core.scanner import scan
from je_file_tree.core.snapshot import pack_snapshot, unpack_snapshot


def _files(folder, contents):
    for name, data in contents.items():
        (folder / name).write_bytes(data)
    return sorted((node for node in scan(folder).root.children if not node.is_dir), key=lambda node: node.name)


def _names(matches):
    return [node.name for node in matches.files]


def test_text_is_found_in_every_encoding_whatever_its_case(tmp_path, monkeypatch):
    monkeypatch.setattr(locale, "getencoding", lambda: "cp950")
    files = _files(tmp_path, {
        "big5.txt": "舊的筆記：資源回收筒 Straße".replace("ß", "ss").encode("cp950"),
        "bom.txt": "\ufeff資源回收筒 STRASSE".encode(),
        "none.txt": b"nothing here",
        "utf16.txt": "資源回收筒 Straße".encode("utf-16"),
        "utf8.txt": "資源回收筒 strasse".encode()})
    everywhere = ["big5.txt", "bom.txt", "utf16.txt", "utf8.txt"]
    assert _names(search_contents(files, "資源回收筒")) == everywhere
    assert _names(search_contents(files, "STRASSE")) == everywhere
    assert _names(search_contents(files, "Nothing")) == ["none.txt"]


def test_letters_with_two_cases_outside_ascii_match_too(tmp_path):
    files = _files(tmp_path, {"a.txt": "ÜBERSICHT der Größe".encode(), "b.txt": b"ubersicht"})
    assert _names(search_contents(files, "übersicht")) == ["a.txt"]


@pytest.mark.parametrize("text", ["needle", "尋找的字", "Ünder"])
def test_a_text_across_two_blocks_is_found_and_the_limit_is_said(tmp_path, monkeypatch, text):
    monkeypatch.setattr(content_search, "_HEAD", 16)
    monkeypatch.setattr(content_search, "_CHUNK", 7)
    data = text.encode()
    files = _files(tmp_path, {f"{gap:02}.txt": b"." * gap + data + b"." * 9 for gap in range(30)})
    assert len(search_contents(files, text).files) == 30
    limited = search_contents(files, text, byte_limit=20)
    assert _names(limited) == [f"{gap:02}.txt" for gap in range(30) if gap + len(data) <= 20]
    assert limited.shortened == 30 - len(limited.files) and limited.read == 30


def test_a_file_of_exactly_the_limit_was_read_completely(tmp_path):
    files = _files(tmp_path, {"exact.txt": b"x" * 20, "longer.txt": b"x" * 21, "empty.txt": b""})
    matches = search_contents(files, "y", byte_limit=20)
    assert (matches.read, matches.shortened, matches.files) == (3, 1, [])


def test_files_that_are_not_text_are_counted(tmp_path):
    files = _files(tmp_path, {"picture.png": b"\x89PNG\r\n\x1a\n\0\0needle", "note.txt": b"needle",
                              "noise.bin": bytes(range(256)) * 9 + b"needle"})
    matches = search_contents(files, "needle")
    assert _names(matches) == ["note.txt"] and (matches.read, matches.binary) == (1, 2)


@pytest.mark.parametrize("attributes", [0x1000, 0x40000, 0x400000])
def test_files_kept_only_online_are_never_opened(tmp_path, monkeypatch, attributes):
    files = _files(tmp_path, {"cloud.txt": b"needle", "here.txt": b"needle"})
    known = unpack_snapshot(files[0].snapshot)
    files[0].snapshot = pack_snapshot(SimpleNamespace(
        st_dev=known.device, st_ino=known.inode, st_mode=known.mode, st_nlink=1, st_size=known.size,
        st_mtime_ns=known.modified_ns, st_ctime_ns=known.changed_ns, st_file_attributes=attributes))
    touched, original = [], archives.stat_snapshot

    def recorded(path):
        touched.append(os.path.basename(path))
        return original(path)
    monkeypatch.setattr(archives, "stat_snapshot", recorded)
    matches = search_contents(files, "needle")
    assert _names(matches) == ["here.txt"] and matches.online == 1 and set(touched) == {"here.txt"}


def test_changed_missing_and_unscanned_files_are_refused(tmp_path):
    files = _files(tmp_path, {"changed.txt": b"needle", "gone.txt": b"needle", "kept.txt": b"needle",
                              "listed.txt": b"needle"})
    (tmp_path / "changed.txt").write_bytes(b"needle, but different")
    (tmp_path / "gone.txt").unlink()
    files[3].snapshot = None  # from a file list, which carries no identity
    matches = search_contents(files, "needle")
    assert _names(matches) == ["kept.txt"] and matches.unreadable == 3


def test_a_link_put_in_a_files_place_is_not_followed(tmp_path):
    files = _files(tmp_path, {"plain.txt": b"needle"})
    outside = tmp_path / "secret"
    outside.write_bytes(b"needle")
    (tmp_path / "plain.txt").unlink()
    try:
        (tmp_path / "plain.txt").symlink_to(outside)
    except OSError:
        pytest.skip("creating links needs a right this account lacks")
    assert search_contents(files, "needle").unreadable == 1


def test_stopping_gives_no_result_and_reads_no_further(tmp_path, monkeypatch):
    files = _files(tmp_path, {f"{number:03}.txt": b"needle" for number in range(300)})
    stop, looked, original = threading.Event(), [], content_search._look

    def look(node, *args):
        looked.append(node)
        if len(looked) == 40:
            stop.set()
        return original(node, *args)
    monkeypatch.setattr(content_search, "_look", look)
    assert search_contents(files, "needle", cancel=stop) is None
    assert len(looked) < 60


def test_order_and_progress_cover_every_file(tmp_path):
    files = _files(tmp_path, {f"{number:03}.txt": b"needle" if number % 3 else b"-" for number in range(200)})
    steps = []
    matches = search_contents(files, "needle", progress=steps.append)
    assert _names(matches) == [node.name for number, node in enumerate(files) if number % 3]
    assert steps == sorted(steps) and steps[-1] == 200
    with pytest.raises(ValueError, match="text"):
        search_contents(files, "")
