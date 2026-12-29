"""Media surveys stay opt-in and account only bounded, stable reads."""

from __future__ import annotations

from functools import partial
import io
import os
import struct
import threading

import pytest
from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from PIL import Image

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_similar_media import avi, box, mkv, mp4
from je_file_tree.core import media_distribution as media
from je_file_tree.core.media_info import read_media, video_dimensions
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_review import CleanupReview
from je_file_tree.gui import i18n, main_window, media_distribution as gui
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import analyse


def _readers(picture=gui.picture_dimensions, video=gui.probe_video):
    return media.MediaReaders(partial(gui.probe_picture, picture=picture), video)


@pytest.fixture
def pictures(tmp_path):
    Image.new("RGB", (48, 24)).save(tmp_path / "one.png")
    Image.new("RGB", (48, 24)).save(tmp_path / "two.JPG")
    (tmp_path / "movie.mp4").write_bytes(mp4(85, 1920, 1080, late=True))
    (tmp_path / "bad.mp4").write_bytes(b"unsupported")
    (tmp_path / "ignored.txt").write_bytes(b"text")
    return tmp_path



def drive_media(monkeypatch, window, inspect):
    """Run ``inspect`` on each media page the window opens, then close the page with its result if still open."""
    host = window.results.host_media

    def hosted(dialog):
        if not window.isVisible():  # a page is visible only inside a shown window; never on screen here
            if QApplication.instance().platformName() != "offscreen":
                window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            window.activateWindow()  # keyboard focus inside the page needs an active window
            _wait(QApplication.instance(), window.isActiveWindow, timeout=5)
        host(dialog)
        assert window.results.tabs.currentWidget() is window.results.media_page
        result = inspect(dialog)
        if dialog in window._path_dialogs and not dialog._finish_waiting:
            dialog.done(result)

    monkeypatch.setattr(window.results, "host_media", hosted)

def test_exact_resolution_and_size_bands_skip_changed_and_duplicate_sources(qapp, pictures):
    os.link(pictures / "one.png", pictures / "alias.png")
    with (pictures / "movie.mp4").open("ab") as stream:
        stream.truncate(1 << 20)
    (pictures / "changed.png").write_bytes((pictures / "one.png").read_bytes())
    root = scan(pictures).root
    (pictures / "changed.png").write_bytes(b"changed")
    found = media.media_distribution(root, _readers(), threading.Event())
    assert found.read == 3 and found.skipped == found.links == found.unknown == 1
    assert not found.failed and not found.limited
    assert [(row.kind, row.value, row.count) for row in found.resolutions] == [
        ("video", (1920, 1080), 1), ("images", (48, 24), 2), ("video", None, 1)]
    assert {(row.kind, row.value, row.count) for row in found.sizes} == {
        ("video", 1, 1), ("images", 0, 2), ("video", 0, 1)}
    total = sum((pictures / name).stat().st_size for name in ("one.png", "two.JPG", "movie.mp4", "bad.mp4"))
    assert sum(row.size for row in found.sizes) == sum(row.size for row in found.resolutions) == total


def test_bounded_reads_cancellation_and_omitted_groups(qapp, pictures, monkeypatch):
    root = scan(pictures).root
    cancel = threading.Event()
    cancel.set()
    assert media.media_distribution(root, _readers(), cancel) is None
    cancel.clear()
    monkeypatch.setattr(media, "MAX_RESOLUTIONS", 1)
    found = media.media_distribution(root, _readers(), cancel)
    assert len(found.resolutions) == 2 and found.truncated and found.read == 3
    assert found.resolutions[-1].value is None
    assert sum(row.count for row in found.sizes) == 4
    monkeypatch.setattr(media, "MAX_FILES", 2)
    limited = media.media_distribution(root, _readers(), cancel)
    assert limited.limited and len(limited.entries) == 2


def test_image_file_size_does_not_limit_header_reads(qapp, tmp_path):
    path = tmp_path / "large.png"
    Image.new("RGB", (200, 100)).save(path)
    with path.open("ab") as file:
        file.truncate(40 << 20)
    result = media.media_distribution(scan(tmp_path).root, _readers(), threading.Event())
    assert result.read == 1 and result.resolutions[0].value == (200, 100)
    assert result.sizes[0].size == 40 << 20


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
        assert dialog.resolutions.rowCount() == 3 and dialog.sizes.rowCount() == 2
        assert dialog.issues.rowCount() == len(dialog.distribution.entries)
        assert dialog.resolutions.index(0, 1).data() == "1920 × 1080"
        assert not dialog.resolutions.index(0, 0).flags() & Qt.ItemFlag.ItemIsEditable
        assert dialog.resolutions.total == dialog.sizes.total
        assert not dialog.tabs.widget(0).grab().isNull()
        dialog.reject()
        return 0

    monkeypatch.setattr(gui, "picture_dimensions", record)
    drive_media(monkeypatch, window, inspect)
    action.trigger()
    assert len(threads) == 2 and all(worker is not threading.current_thread() for worker in threads)
    assert not window._path_dialogs


def test_stop_rejects_late_results_and_releases_reader(window, qapp, pictures, monkeypatch):
    entered = threading.Event()

    def waiting(_root, _readers, cancel, _progress, *, previous, changes=None):
        entered.set()
        assert cancel.wait(10)
        return media.MediaDistribution((media.MediaBucket("images", (1, 1)),), (), (), 1, 0, 0, False, False)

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
    found = media.media_distribution(scan(tmp_path).root, _readers(record), threading.Event())
    assert found.resolutions[0].value == (640, 320)
    assert sizes == [64 << 10]
    # Two APP2 blocks precede the JPEG frame header.
    path.write_bytes(jpeg[:2] + (bytes.fromhex("ff e2 80 02") + bytes(32768)) * 2 + jpeg[2:])
    sizes.clear()
    found = media.media_distribution(scan(tmp_path).root, _readers(record), threading.Event())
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

    assert media.media_distribution(scan(tmp_path).root, _readers(picture), cancel) is None
    assert len(threads) == len(set(threads)) == 4


def test_hard_link_retries_a_failed_alias_once(tmp_path):
    path = tmp_path / "one.png"
    path.write_bytes(b"image")
    os.link(path, tmp_path / "two.png")
    os.link(path, tmp_path / "three.png")
    replies = iter([(-1, -1), (20, 10)])
    result = media.media_distribution(scan(tmp_path).root, _readers(lambda _: next(replies)), threading.Event())
    assert result.read == 1 and result.links == 2 and not result.failed
    report, = result.formats
    assert report.success == report.attempts == 1 and len(report.files) == 3
    assert sum(entry.elapsed_ns > 0 for entry in report.files) == 2
    primary, = [e.node for e in result.entries if e.included]
    assert all(e.counted is primary for e in result.entries if not e.included)
    assert sum(row.size for row in result.sizes) == path.stat().st_size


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


def test_reading_a_whole_media_range_keeps_model_calls_bounded(window, monkeypatch):
    class CountingModel(gui.MediaFilesModel):
        calls = 0

        def columnCount(self, *args):  # noqa: N802 - Qt
            self.calls += 1
            return super().columnCount(*args)

    monkeypatch.setattr(gui, "MediaFilesModel", CountingModel)
    queued = []
    monkeypatch.setattr(window.review_queue, "add", lambda nodes, _source: queued.append(nodes))
    root = Node("media", True)
    dialog = gui.MediaDialog(root, "auto", partial=False, parent=window)
    try:
        entries = [media.MediaFile(Node(f"{i}.png", False, parent=root, size=i), (12, 16)) for i in range(500)]
        dialog._open_source(entries, "")
        dialog.gallery.check.click()
        model = dialog.files
        expected = [model.row_at(row) for row in range(len(entries))]
        model.calls = 0
        assert dialog._selected_files() == expected
        dialog.queue_button.click()
        assert queued == [[entry.node for entry in expected]]
        assert not dialog.requested_trash
        assert model.calls < 50
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_media_uses_qt_row_membership_and_order_for_split_and_sorted_selections(window, monkeypatch):
    queued = []
    monkeypatch.setattr(window.review_queue, "add", lambda nodes, _source: queued.append(nodes))
    root = Node("media", True)
    dialog = gui.MediaDialog(root, "auto", partial=False, parent=window)
    try:
        dialog._open_source([media.MediaFile(Node(f"{i}.png", False, parent=root, size=i), (12, 16))
                             for i in range(12)], "")
        model = dialog.files
        selection = dialog.gallery.selectionModel()
        last = model.columnCount() - 1
        assert not dialog._selected_files()
        selection.select(model.index(0, 0), QItemSelectionModel.Select)
        dialog.queue_button.click()
        dialog.trash.click()
        assert not dialog._selected_files() and not queued and not dialog.requested_trash
        selection.select(QItemSelection(model.index(0, 1), model.index(0, last)), QItemSelectionModel.Select)
        selection.select(model.index(1, last), QItemSelectionModel.Select)
        assert dialog._selected_files() == [model.row_at(0)]
        dialog.queue_button.click()
        assert queued == [[model.row_at(0).node]]
        selection.clearSelection()
        for first, end in ((9, 10), (2, 4), (7, 9)):
            selection.select(QItemSelection(model.index(first, 0), model.index(end, last)), QItemSelectionModel.Select)
        for order in (Qt.DescendingOrder, Qt.AscendingOrder):
            model.sort(1, order)
            expected = [model.row_at(index.row()) for index in selection.selectedRows()]
            assert len(expected) == 7
            assert dialog._selected_files() == expected
            dialog.queue_button.click()
            assert queued[-1] == [entry.node for entry in expected] and not dialog.requested_trash
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_queue_selected_media_without_requesting_trash(window, qapp, pictures, monkeypatch):
    window.results.show_outcome(analyse(scan(pictures)))
    window._update_actions()
    moves = []
    monkeypatch.setattr(window, "move_to_trash", moves.append)

    def inspect(dialog):
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        dialog.all_files.click()
        dialog.file_table.selectRow(0)
        chosen = dialog._selected_files()[0].node
        assert dialog.queue_button.isVisible() and dialog.queue_button.isEnabled()
        dialog.queue_button.click()
        assert not dialog.requested_trash
        assert list(window.review_queue.queue.plan().sources) == [chosen]
        return dialog.result()

    drive_media(monkeypatch, window, inspect)
    window.show_media_distribution()
    assert not moves and window.review_queue.open.isVisible()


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
        # Closing the page releases the reader before the confirmation (``confirm`` checks it), so the
        # question may already have been asked here.
        return dialog.result()

    reviewed = []

    def review(dialog):
        reviewed.append(sorted(node.name for node in dialog.selected_nodes()))
        return QDialog.DialogCode.Accepted

    drive_media(monkeypatch, window, inspect)
    monkeypatch.setattr(CleanupReview, "exec", review)
    monkeypatch.setattr(main_window, "confirm_entry_move", confirm)
    monkeypatch.setattr(window, "_start_trash", lambda _root, nodes, *_args: started.extend(nodes))
    window.show_media_distribution()
    assert len(prompts) == 1
    # Two pictures chosen in the media page get the review table before the question; one does not.
    assert reviewed == ([["one.png", "two.JPG"]] if approve else [])
    assert {node.name for node in started} == ({"one.png", "two.JPG"} if approve else set())
    assert (pictures / "one.png").exists() and (pictures / "two.JPG").exists()


def test_unknown_resolution_and_failures_remain_distinct_and_retry_only_errors(tmp_path, qapp):
    Image.new("RGB", (99, 66)).save(tmp_path / "valid.png")
    (tmp_path / "extra.raw").write_bytes(b"raw")
    (tmp_path / "movie.ts").write_bytes(b"movie")
    (tmp_path / "denied.jpg").write_bytes(b"locked")
    (tmp_path / "missing.gif").write_bytes(b"removed")
    root = scan(tmp_path).root
    (tmp_path / "missing.gif").unlink()

    def picture(stream, size, suffix, cancel):
        if suffix == ".jpg":
            raise PermissionError
        return gui.probe_picture(stream, size, suffix, cancel, gui.picture_dimensions)

    readers = media.MediaReaders(picture, lambda *_: None)
    progress = []
    result = media.media_distribution(root, readers, threading.Event(), lambda counts: progress.append(counts.copy()))
    assert progress[-1] == {media.Category.SUCCESS: 1, media.Category.UNKNOWN: 2, media.Category.FAILURE: 2}
    assert {item.node.name: item.issue for item in result.entries if item.issue} == {
        "extra.raw": media.Issue.UNSUPPORTED, "movie.ts": media.Issue.FFPROBE,
        "denied.jpg": media.Issue.DENIED, "missing.gif": media.Issue.MISSING}
    expected = (tmp_path / "valid.png").stat().st_size + 8
    assert sum(row.size for row in result.sizes) == sum(row.size for row in result.resolutions) == expected
    assert {item.node.name for row in result.resolutions if row.value is None
            for item in row.files} == {"extra.raw", "movie.ts"}

    def retry(stream, *_args):
        assert stream.read() in (b"movie", b"locked")
        return 320, 240

    after = media.media_distribution(root, media.MediaReaders(retry, retry), threading.Event(), previous=result)
    assert (after.read, after.unknown, after.failed) == (3, 1, 1)
    assert sum(row.size for row in after.sizes) == expected + 6
    assert (result.read, result.unknown, result.failed) == (1, 2, 2)
    assert [item.node.name for item in after.entries if item.failed] == ["missing.gif"]


def test_change_during_unknown_header_read_invalidates_size(tmp_path):
    path = tmp_path / "video.ts"
    path.write_bytes(b"before")

    def change(*_args):
        path.write_bytes(b"afterwards")
        raise ValueError

    result = media.media_distribution(scan(tmp_path).root, _readers(video=change), threading.Event())
    assert result.entries[0].issue == media.Issue.CHANGED
    assert result.skipped == 1 and not result.sizes and not result.resolutions


def test_dimensions_do_not_require_a_video_duration(tmp_path):
    (tmp_path / "live.mp4").write_bytes(mp4(0, 640, 400))
    result = media.media_distribution(scan(tmp_path).root, _readers(video=lambda *_: pytest.fail("fallback")),
                                      threading.Event())
    assert result.read == 1 and result.resolutions[0].value == (640, 400)


def test_dialog_reports_issues_and_retry_preserves_previous_results_on_cancel(window, qapp, tmp_path, monkeypatch):
    (tmp_path / "sample.ts").write_bytes(b"trailer")
    Image.new("RGB", (33, 22)).save(tmp_path / "good.png")
    entered = threading.Event()
    calls = []

    def probe(_stream, _size, cancel):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError
        if len(calls) == 2:
            entered.set()
            assert cancel.wait(5)
            raise media.ArchiveCancelledError
        return 800, 600

    monkeypatch.setattr(gui, "probe_video", probe)
    dialog = gui.MediaDialog(scan(tmp_path).root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    try:
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        first = dialog.distribution
        assert first.failed == 1 and first.read == 1 and first.skipped == 0
        assert dialog.retry.isEnabled() and dialog.issues.rowCount() == len(dialog.distribution.entries)
        dialog.tabs.setCurrentWidget(dialog.issue_table)
        dialog.issue_table.selectRow(0)
        assert dialog.path.full_text() == str(tmp_path / "sample.ts")
        assert dialog.hint.text() == tr("distribution_reason_timeout")
        assert not dialog.details.isVisible() and not dialog.trash.isVisible()
        dialog.tabs.setCurrentIndex(0)
        dialog.resolutions.sort(1, Qt.SortOrder.AscendingOrder)
        dialog.tabs.currentWidget().table.selectRow(0)
        dialog.details.click()
        dialog.file_table.selectRow(0)
        assert dialog.files.index(0, 2).data() == tr("distribution_unknown")
        assert dialog.trash.isEnabled()
        dialog.back.click()
        dialog.retry.click()
        _wait(qapp, entered.is_set)
        dialog.stop.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.distribution is first and dialog.retry.isEnabled()
        dialog.retry.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.distribution.read == 2 and not dialog.distribution.failed
        assert not dialog.retry.isEnabled() and dialog.issues.rowCount() == 2
        assert dialog.resolutions.total == sum(row.size for row in first.sizes)
        assert len(calls) == 3
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_text_ts_and_scalable_svg_are_distinguished_from_failures(window, qapp, tmp_path, monkeypatch):
    (tmp_path / "app.ts").write_bytes(b"export const version: number = 42;")
    (tmp_path / "locale.ts").write_bytes(b'<?xml version="1.0"?>\n<TS version="2.1"></TS>')
    (tmp_path / "movie.ts").write_bytes(bytes(188) + b"video")
    (tmp_path / "icon.svg").write_text('<svg viewBox="0 0 36 24"/>')
    (tmp_path / "pixel.svg").write_text('<svg width="36.0px" height="24"/>')
    (tmp_path / "empty.png").touch()
    (tmp_path / "bad.svg").write_bytes(b"<svg")
    calls = []

    def probe(stream, *_args):
        calls.append(stream.read())
        return 1920, 1080

    monkeypatch.setattr(gui, "probe_video", probe)
    dialog = gui.MediaDialog(scan(tmp_path).root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    try:
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        result = dialog.distribution
        assert calls == [bytes(188) + b"video"]
        assert (result.read, result.skipped, result.failed) == (1, 2, 0)
        assert result.vectors == result.unknown == 2
        vectors, = [row for row in result.resolutions if row.value == media.Category.VECTOR]
        assert vectors.count == 2
        assert any("viewBox 0 0 36 24" in gui._resolution(e) for e in vectors.files)
        assert {e.node.name: e.issue for e in result.entries if e.issue} == {
            "app.ts": media.Issue.TEXT, "locale.ts": media.Issue.TEXT, "icon.svg": media.Issue.VECTOR,
            "empty.png": media.Issue.EMPTY, "bad.svg": media.Issue.MALFORMED, "pixel.svg": media.Issue.VECTOR}
        retryable = {e.node.name for e in result.entries if e.retryable}
        assert "empty.png" not in retryable and "bad.svg" in retryable, "a retry rereads size 0: never offered"
        assert {e.node.name for row in result.sizes for e in row.files} == {
            "movie.ts", "icon.svg", "pixel.svg", "empty.png", "bad.svg"}
        dialog.tabs.setCurrentWidget(dialog.issue_table)
        assert dialog.issue_filter.isVisible() and dialog.issue_filter.count() == 8
        dialog.issue_filter.setCurrentIndex(dialog.issue_filter.findText("2 · .ts", Qt.MatchFlag.MatchStartsWith))
        assert "2 · .ts" in dialog.issue_filter.currentText()
        assert dialog.issues.rowCount() == 2
        dialog.issue_table.selectRow(0)
        assert dialog.hint.text() == tr("distribution_reason_text")
        dialog.issue_filter.setCurrentIndex(0)
        assert dialog.issues.rowCount() == 7 and dialog.path.isHidden()
        dialog.tabs.setCurrentIndex(0)
        assert dialog.issue_filter.isHidden()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_long_movie_skips_large_tables_before_the_track_header():
    class Meter(io.BytesIO):
        bytes_read = 0

        def read(self, size=-1):
            data = super().read(size)
            self.bytes_read += len(data)
            return data

    data = mp4(1200, 1920, 1080, late=True)
    offset = data.index(b"moov")
    payload = box(b"free", bytes(5 << 20)) + data[offset + 4:]
    movie = data[:offset - 4] + box(b"moov", payload)
    stream = Meter(movie)
    assert video_dimensions(stream, len(movie), ".mp4") == (1920, 1080)
    assert stream.bytes_read < 1024


@pytest.mark.parametrize(("unit", "expected"), [("auto", "1.0 MB"), ("KB", "1,024.0 KB")])
def test_media_default_megabytes_and_explicit_override(window, qapp, tmp_path, unit, expected):
    path = tmp_path / "photo.png"
    Image.new("RGB", (50, 40)).save(path)
    large = tmp_path / "large.png"
    Image.new("RGB", (80, 60)).save(large)
    with large.open("ab") as file:
        file.truncate(1 << 20)
    dialog = gui.MediaDialog(scan(tmp_path).root, unit, partial=False, parent=window)
    try:
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        if unit == "auto":
            assert dialog.sizes.index(1, 1).data() == "0.0 MB – < 1.0 MB"
            assert dialog.resolutions.index(1, 3).data() == "< 0.1 MB"
            assert "1.0 MB" in dialog.status.text()
            assert dialog.sizes.label(media.MediaBucket("video", 4)) == "≥ 1,024.0 MB"
        assert dialog.resolutions.index(0, 3).data() == expected
        dialog.tabs.currentWidget().table.selectRow(0)
        dialog.details.click()
        dialog.file_table.selectRow(0)
        assert dialog.files.index(0, 1).data() == expected
        assert expected in dialog.selection.text()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_link_filter_shows_each_scanned_path_and_counted_source(window, tmp_path):
    path = tmp_path / "logo.svg"
    path.write_text('<svg viewBox="0 0 50 50"/>')
    os.link(path, tmp_path / "copy.svg")
    root = scan(tmp_path).root
    result = media.media_distribution(root, _readers(), threading.Event())
    assert result.vectors == result.links == 1 and not result.can_retry
    dialog = gui.MediaDialog(root, "auto", partial=False, parent=window)
    try:
        dialog._display(result)
        dialog.tabs.setCurrentWidget(dialog.issue_table)
        dialog.issue_filter.setCurrentIndex(2)
        assert dialog.issues.rowCount() == 1
        dialog.issue_table.selectRow(0)
        paths = {dialog.issues.index(0, n).data() for n in (3, 4)}
        assert paths == {str(path), str(tmp_path / "copy.svg")}
        assert dialog.issues.index(0, 4).data() in dialog.counted.full_text()
        assert not dialog.trash.isEnabled()
        assert dialog.sizes.total == path.stat().st_size
    finally:
        dialog.reject()
        dialog.deleteLater()


@pytest.mark.parametrize("raw_first", [True, False])
def test_retry_missing_video_reader_survives_unsupported_link_in_either_order(tmp_path, raw_first):
    raw = tmp_path / "a.raw"
    raw.write_bytes(b"movie")
    os.link(raw, tmp_path / "b.ts")
    root = scan(tmp_path).root
    root.children.sort(key=lambda node: node.name, reverse=not raw_first)
    cancel = threading.Event()
    unavailable = media.MediaReaders(lambda *_: None, lambda *_: None)
    first = media.media_distribution(root, unavailable, cancel)
    assert first.can_retry and first.unknown == first.links == 1
    assert {e.node.name: e.issue for e in first.entries} == {
        "a.raw": media.Issue.DUPLICATE, "b.ts": media.Issue.FFPROBE}
    assert sum(row.size for row in first.sizes) == raw.stat().st_size

    attempts = iter([(320, 240)])
    available = media.MediaReaders(unavailable.picture, lambda *_: next(attempts))
    result = media.media_distribution(root, available, cancel, previous=first)
    assert result.read == result.links == 1 and not result.can_retry
    assert result.resolutions[0].value == (320, 240)
    assert sum(row.size for row in result.sizes) == raw.stat().st_size
    assert media.media_distribution(root, available, cancel, previous=result) == result


@pytest.mark.parametrize("changed", [False, True])
def test_retry_unknown_rechecks_each_link_and_respects_snapshot(tmp_path, changed):
    path = tmp_path / "source.png"
    path.write_bytes(b"data")
    os.link(path, tmp_path / "alias.png")
    root = scan(tmp_path).root

    def unknown(*_args):
        raise media.UnrecognizedImageError

    first = media.media_distribution(root, media.MediaReaders(unknown, unknown), threading.Event())
    assert first.unknown == first.links == 1 and first.can_retry
    primary, = (e.node for e in first.entries if e.included)
    if changed:
        os.unlink(primary.path)
        survivor, = (e.node for e in first.entries if e.counted)
        with open(survivor.path, "ab") as stream:
            stream.write(b"changed")

    # Reads of the same identity are serialized even when the pool has free slots.
    attempts = iter([False, True])

    def retry(*_args):
        if not next(attempts):
            raise PermissionError
        return 3, 4

    result = media.media_distribution(root, media.MediaReaders(retry, retry), threading.Event(), previous=first)
    assert result.links == 0
    if changed:
        assert {e.issue for e in result.entries} == {media.Issue.CHANGED, media.Issue.MISSING}
        assert not result.sizes and not result.resolutions
    else:
        assert result.read == result.failed == 1
        assert sum(row.size for row in result.sizes) == 4
        assert all(e.node is not primary for row in result.sizes for e in row.files)


def test_an_open_media_page_follows_a_language_switch(window, pictures):
    dialog = gui.MediaDialog(scan(pictures).root, "auto", partial=False, parent=window)
    try:
        i18n.set_language("zh-TW")
        dialog.retranslate()
        assert dialog.read.text() == tr("distribution_start") and dialog.trash.text() == tr("action_trash")
        assert dialog.tabs.tabText(0) == tr("distribution_resolution")
        assert dialog.kind.itemText(0) == tr("largest_show_all") and dialog.kind.itemData(0) == ""
        assert dialog.mode.itemText(dialog.mode.findData(True)) == tr("media_quick")
        assert dialog.readers.itemText(dialog.readers.findData(2)) == tr("media_survey_readers", n=2)
        assert dialog.hint.text() == tr("distribution_hint") and dialog.close_page.text() == tr("media_close_page")
        title = dialog.resolutions.headerData(0, Qt.Orientation.Horizontal)
        assert title == tr(dialog.resolutions.columns()[0].title_key)
    finally:
        i18n.set_language("en")
        dialog.reject()
