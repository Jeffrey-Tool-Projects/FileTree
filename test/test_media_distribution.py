"""Media surveys stay opt-in and account only bounded, stable reads."""

from __future__ import annotations

import io
import os
import struct
import threading

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from PIL import Image

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_similar_media import avi, mkv, mp4
from je_file_tree.core import media_distribution as media
from je_file_tree.core.media_info import read_media
from je_file_tree.core.scanner import scan
from je_file_tree.gui import main_window, media_distribution as gui
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import analyse


@pytest.fixture
def pictures(tmp_path):
    Image.new("RGB", (48, 24)).save(tmp_path / "one.png")
    Image.new("RGB", (48, 24)).save(tmp_path / "two.JPG")
    (tmp_path / "movie.mp4").write_bytes(mp4(85, 1920, 1080, late=True))
    (tmp_path / "bad.mp4").write_bytes(b"unsupported")
    (tmp_path / "ignored.txt").write_bytes(b"text")
    return tmp_path


def test_exact_resolution_and_size_bands_skip_changed_and_duplicate_sources(qapp, pictures):
    os.link(pictures / "one.png", pictures / "alias.png")
    with (pictures / "movie.mp4").open("ab") as stream:
        stream.truncate(1 << 20)
    (pictures / "changed.png").write_bytes((pictures / "one.png").read_bytes())
    root = scan(pictures).root
    (pictures / "changed.png").write_bytes(b"changed")
    found = media.media_distribution(root, gui.picture_dimensions, threading.Event())
    assert found.read == 3 and found.skipped == 3 and not found.limited
    assert [(row.kind, row.value, row.count) for row in found.resolutions] == [
        ("video", (1920, 1080), 1), ("images", (48, 24), 2)]
    assert {(row.kind, row.value, row.count) for row in found.sizes} == {("video", 1, 1), ("images", 0, 2)}
    total = sum((pictures / name).stat().st_size for name in ("one.png", "two.JPG", "movie.mp4"))
    assert sum(row.size for row in found.sizes) == sum(row.size for row in found.resolutions) == total


def test_bounded_reads_cancellation_and_omitted_groups(qapp, pictures, monkeypatch):
    root = scan(pictures).root
    cancel = threading.Event()
    cancel.set()
    assert media.media_distribution(root, gui.picture_dimensions, cancel) is None
    cancel.clear()
    monkeypatch.setattr(media, "MAX_RESOLUTIONS", 1)
    found = media.media_distribution(root, gui.picture_dimensions, cancel)
    assert len(found.resolutions) == 1 and found.truncated and found.read == 3
    assert sum(row.count for row in found.sizes) == 3
    monkeypatch.setattr(media, "MAX_FILES", 2)
    limited = media.media_distribution(root, gui.picture_dimensions, cancel)
    assert limited.limited and limited.read + limited.skipped == 2
    monkeypatch.setattr(media, "MAX_IMAGE_BYTES", 1)
    original = media.opened

    def videos_only(node):
        assert node.name.endswith(".mp4")
        return original(node)

    monkeypatch.setattr(media, "opened", videos_only)
    monkeypatch.setattr(media, "MAX_FILES", 100)
    result = media.media_distribution(root, gui.picture_dimensions, cancel)
    assert result.read == 1 and result.resolutions[0].kind == "video"


def test_action_defers_read_until_click_and_displays_real_aggregates(window, qapp, pictures, monkeypatch):
    action = window._actions["media_distribution"]
    assert not action.isEnabled()
    window.results.show_outcome(analyse(scan(pictures)))
    window._update_actions()
    assert action.isEnabled()
    threads = []
    original = gui.picture_dimensions

    def record(data):
        threads.append(threading.current_thread())
        return original(data)

    def inspect(dialog):
        assert dialog in window._path_dialogs and window.operation_busy
        assert not threads and dialog.worker is None
        dialog.show()
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.resolutions.rowCount() == 2 and dialog.sizes.rowCount() == 2
        assert dialog.resolutions.index(0, 1).data() == "1920 × 1080"
        assert not dialog.resolutions.index(0, 0).flags() & Qt.ItemFlag.ItemIsEditable
        assert dialog.resolutions.total == dialog.sizes.total
        assert not dialog.tabs.widget(0).grab().isNull()
        dialog.reject()
        return 0

    monkeypatch.setattr(gui, "picture_dimensions", record)
    monkeypatch.setattr(gui.MediaDialog, "exec", inspect)
    action.trigger()
    assert len(threads) == 2 and all(worker is not threading.current_thread() for worker in threads)
    assert not window._path_dialogs


def test_stop_rejects_late_results_and_releases_reader(window, qapp, pictures, monkeypatch):
    entered = threading.Event()

    def waiting(_root, _picture, cancel, _progress):
        entered.set()
        assert cancel.wait(10)
        return media.MediaDistribution((media.MediaBucket("images", (1, 1)),), (), 1, 0, False, False)

    monkeypatch.setattr(gui, "media_distribution", waiting)
    dialog = gui.MediaDialog(scan(pictures).root, "auto", partial=True, parent=window)
    dialog.read.click()
    _wait(qapp, entered.is_set)
    dialog.stop.click()
    _wait(qapp, lambda: dialog.worker is None)
    assert not dialog.resolutions.rowCount() and dialog.status.text() == tr("namespace_reason_cancelled")
    entered.clear()
    dialog.read.click()
    _wait(qapp, entered.is_set)
    dialog.reject()
    _wait(qapp, lambda: not dialog._finish_waiting)
    assert not dialog.resolutions.rowCount()
    dialog.deleteLater()


def test_image_reads_only_the_prefix_and_retries_large_metadata(qapp, tmp_path):
    image = io.BytesIO()
    Image.new("RGB", (640, 320)).save(image, "JPEG")
    jpeg = image.getvalue()
    path = tmp_path / "photo.jpg"
    sizes = []

    def record(data):
        sizes.append(len(data))
        return gui.picture_dimensions(data)

    path.write_bytes(jpeg + bytes(1 << 20))
    found = media.media_distribution(scan(tmp_path).root, record, threading.Event())
    assert found.resolutions[0].value == (640, 320)
    assert sizes == [64 << 10]
    # Two APP2 blocks precede the JPEG frame header.
    path.write_bytes(jpeg[:2] + (bytes.fromhex("ff e2 80 02") + bytes(32768)) * 2 + jpeg[2:])
    sizes.clear()
    found = media.media_distribution(scan(tmp_path).root, record, threading.Event())
    assert found.resolutions[0].value == (640, 320)
    assert sizes == [64 << 10, path.stat().st_size]


@pytest.mark.parametrize("suffix", [".mkv", ".webm", ".avi"])
def test_video_payload_is_not_read_after_a_complete_header(suffix):
    payload = bytes(1 << 20)
    if suffix == ".avi":
        body = avi(90, 1280, 720)[8:] + b"JUNK" + struct.pack("<I", len(payload)) + payload
        data = b"RIFF" + struct.pack("<I", len(body)) + body
    else:
        data = mkv(90, 1280, 720, unknown=suffix == ".webm", payload=payload)
    stream = io.BytesIO(data)
    info = read_media(stream, len(stream.getbuffer()), suffix)
    assert (info.width, info.height, info.duration) == (1280, 720, 90)
    assert stream.tell() == 64 << 10


def test_video_tracks_after_large_tags_are_still_found():
    data = mkv(90, 1280, 720, "film" * 24000)
    info = read_media(io.BytesIO(data), len(data), ".mkv")
    assert (info.width, info.height, info.duration) == (1280, 720, 90)


def test_concurrent_readers_stop_before_queued_files_are_opened(tmp_path):
    for n in range(20):
        (tmp_path / f"{n}.png").write_bytes(b"image")
    cancel = threading.Event()
    ready = threading.Barrier(4, action=cancel.set, timeout=5)
    threads = []

    def picture(_data):
        threads.append(threading.get_ident())
        ready.wait()
        return 20, 10

    assert media.media_distribution(scan(tmp_path).root, picture, cancel) is None
    assert len(threads) == len(set(threads)) == 4


def test_hard_link_retries_a_failed_alias_once(tmp_path):
    path = tmp_path / "one.png"
    path.write_bytes(b"image")
    os.link(path, tmp_path / "two.png")
    os.link(path, tmp_path / "three.png")
    replies = iter([(-1, -1), (20, 10)])
    result = media.media_distribution(scan(tmp_path).root, lambda _: next(replies), threading.Event())
    assert result.read == 1 and result.skipped == 2


def _check_resolution_files(dialog, pictures):
    cards = dialog.tabs.currentWidget()
    row = next(i for i, group in enumerate(dialog.resolutions.rows()) if group.kind == "images")
    cards.tiles.setCurrentIndex(dialog.resolutions.index(row, 0))
    assert dialog.details.isEnabled()
    dialog.details.click()
    assert dialog.file_table.isVisible() and not dialog.trash.isEnabled()
    assert {dialog.files.index(i, 4).data() for i in range(2)} == {
        str(pictures / "one.png"), str(pictures / "two.JPG")}
    dialog.file_table.selectRow(0)
    dialog.back.click()


@pytest.mark.parametrize("approve", [True, False])
def test_group_members_sort_selection_and_trash_confirmation(window, qapp, pictures, monkeypatch, approve):
    window.results.show_outcome(analyse(scan(pictures)))
    window._update_actions()
    started, prompts = [], []

    def confirm(_parent, _title, message):
        assert not window.operation_busy
        prompts.append(message)
        return QMessageBox.StandardButton.Yes if approve else QMessageBox.StandardButton.No

    def inspect(dialog):
        if qapp.platformName() != "offscreen":
            dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        _check_resolution_files(dialog, pictures)
        dialog.tabs.setCurrentIndex(1)
        assert not dialog.details.isEnabled()
        table = dialog.tabs.currentWidget().table
        row = next(i for i, group in enumerate(dialog.sizes.rows()) if group.kind == "images")
        table.selectRow(row)
        table.activated.emit(dialog.sizes.index(row, 0))
        assert not dialog.trash.isEnabled()
        dialog.file_table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        dialog.file_table.selectRow(0)
        dialog.file_table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        assert dialog.path.full_text() == str(pictures / "one.png")
        assert "48 × 24" in dialog.selection.text()
        if approve:
            flags = QItemSelectionModel.SelectionFlag
            dialog.file_table.selectionModel().select(dialog.files.index(0, 0), flags.Select | flags.Rows)
            assert dialog.path.isHidden()
            dialog.trash.click()
        else:
            dialog.file_table.setFocus()
            qapp.processEvents()
            assert dialog.file_table.hasFocus()
            QTest.keyClick(dialog.file_table, Qt.Key.Key_Delete)
        assert not started and not prompts
        return dialog.result()

    monkeypatch.setattr(gui.MediaDialog, "exec", inspect)
    monkeypatch.setattr(main_window, "confirm_entry_move", confirm)
    monkeypatch.setattr(window, "_start_trash", lambda _root, nodes, *_args: started.extend(nodes))
    window.show_media_distribution()
    assert len(prompts) == 1
    assert {node.name for node in started} == ({"one.png", "two.JPG"} if approve else set())
    assert (pictures / "one.png").exists() and (pictures / "two.JPG").exists()
