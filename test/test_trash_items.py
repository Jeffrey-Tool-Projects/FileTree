"""Seeing a bin's contents and retrying entries a Recycle Bin move kept because they changed."""

import struct
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.core import trash_items
from je_file_tree.core.trash_items import TrashItem, TrashListing, parse_receipt, parse_trashinfo
from je_file_tree.gui import file_actions, i18n, notices, trash_view
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.trash_retry import entry_at

_FILETIME_2026 = 116_444_736_000_000_000 + 1_780_000_000 * 10_000_000


def _receipt_v2(path: str, size: int) -> bytes:
    text = (path + "\0").encode("utf-16-le")
    return struct.pack("<qqqI", 2, size, _FILETIME_2026, len(text) // 2) + text


def test_windows_receipts_of_both_versions_are_read() -> None:
    item = parse_receipt(_receipt_v2("C:\\Users\\me\\Downloads\\setup.exe", 4096))
    assert item == TrashItem("setup.exe", "C:\\Users\\me\\Downloads\\setup.exe", 4096, 1_780_000_000.0)
    old = struct.pack("<qqq", 1, 10, _FILETIME_2026) + "D:\\a.txt".encode("utf-16-le").ljust(520, b"\0")
    assert parse_receipt(old).original == "D:\\a.txt"
    with pytest.raises(ValueError):
        parse_receipt(b"short")
    with pytest.raises(ValueError):
        parse_receipt(struct.pack("<qqq", 9, 0, 0) + b"\0" * 8)


def test_a_freedesktop_record_names_the_original_path_and_time() -> None:
    item = parse_trashinfo("[Trash Info]\nPath=/home/me/My%20Files/a.txt\nDeletionDate=2026-11-01T10:00:00\n", "a.txt")
    assert item.name == "a.txt" and item.original == "/home/me/My Files/a.txt" and item.deleted is not None


def test_only_items_still_in_the_bin_are_listed_and_leftovers_counted(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trash_items, "_current_sid", lambda: "S-1-5-21-test")
    folder = tmp_path / "$Recycle.Bin" / "S-1-5-21-test"
    folder.mkdir(parents=True)
    (folder / "$IABC.txt").write_bytes(_receipt_v2("C:\\kept.txt", 5))
    (folder / "$RABC.txt").write_bytes(b"kept!")
    (folder / "$IGONE.txt").write_bytes(_receipt_v2("C:\\gone.txt", 7))  # its payload was removed
    listing = trash_items._windows(str(tmp_path), None, 100)
    assert [item.name for item in listing.items] == ["kept.txt"] and listing.orphans == 1 and listing.complete
    files, info = tmp_path / "Trash" / "files", tmp_path / "Trash" / "info"
    files.mkdir(parents=True)
    info.mkdir()
    (files / "a.txt").write_bytes(b"abc")
    (info / "a.txt.trashinfo").write_text("[Trash Info]\nPath=/x/a.txt\n", encoding="utf-8")
    (info / "b.txt.trashinfo").write_text("[Trash Info]\nPath=/x/b.txt\n", encoding="utf-8")
    listing = trash_items._freedesktop(tmp_path / "Trash", None, 100)
    assert [(item.name, item.size) for item in listing.items] == [("a.txt", 3)] and listing.orphans == 1


def test_the_contents_window_lists_items_and_leftovers(qapp: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    listing = TrashListing((TrashItem("photo.jpg", "C:\\Pictures\\photo.jpg", 2048, 1_780_000_000.0),), True,
                           orphans=3)
    monkeypatch.setattr(trash_view, "list_trash", lambda _root, **_kw: listing)
    dialog = trash_view.TrashContentsDialog(["C:\\"], "C:\\", "auto")
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 1)
        assert dialog.model.index(0, 1).data() == "C:\\Pictures"
        assert i18n.tr("trash_view_orphans", count="3") in dialog.status.text()
        assert dialog.cards.tiles.model() is dialog.proxy
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_a_changed_entry_is_offered_again_and_moves_after_a_rescan(window: MainWindow, qapp: QApplication,
                                                                   sample_tree: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    notes = sample_tree / "notes.txt"
    assert entry_at(root, str(notes)) is not None and entry_at(root, str(sample_tree / "missing")) is None
    notes.write_bytes(b"n" * 160)  # changed after the scan: the move keeps it
    questions = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args: questions.append(args[2]) or QMessageBox.StandardButton.Yes)
    moved = []
    monkeypatch.setattr(file_actions, "trash_receipt", lambda path: moved.append(path) or True)
    offered = []
    monkeypatch.setattr(notices, "present", lambda box: offered.append(box) or True)
    finished = []
    original = window._trash_finished
    monkeypatch.setattr(window, "_trash_finished",
                        lambda result, *rest: finished.append(result) or original(result, *rest))
    window.move_to_trash([entry_at(root, str(notes))])
    _wait(qapp, lambda: finished)
    assert [(node.name, reason) for node, reason in finished[0].skipped] == [("notes.txt", "changed")], finished[0]
    _wait(qapp, lambda: offered)
    assert moved == [] and len(questions) == 1
    box = offered[-1]
    assert str(notes) in box.text()
    retry = next(button for button in box.buttons() if button.text() == i18n.tr("trash_retry"))
    retry.click()  # rescans the folder, then asks again for what is there now
    _wait(qapp, lambda: moved == [str(notes)], timeout=20)
    assert len(questions) == 2  # a fresh question before the move


def test_mac_listing_shows_the_trash_folders_of_the_chosen_volume(tmp_path, monkeypatch):
    root, home = tmp_path / "volume", tmp_path / "home"
    (root / ".Trashes" / "42").mkdir(parents=True)
    (root / ".Trashes" / "42" / "on volume").write_bytes(b"v")
    (home / ".Trash").mkdir(parents=True)
    (home / ".Trash" / "in home").write_bytes(b"h")
    (home / ".Trash" / ".DS_Store").write_bytes(b"view settings")
    monkeypatch.setattr(trash_items.sys, "platform", "darwin")
    monkeypatch.setattr(trash_items.os, "getuid", lambda: 42, raising=False)
    monkeypatch.setattr(trash_items.Path, "home", classmethod(lambda _cls: home))
    listing = trash_items.list_trash(str(root))
    assert listing.complete and {item.name for item in listing.items} == {"on volume", "in home"}
    limited = trash_items.list_trash(str(root), limit=1)
    assert not limited.complete and limited.error == "more than 1 items" and len(limited.items) == 1
