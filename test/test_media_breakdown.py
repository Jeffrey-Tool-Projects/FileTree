"""Group captured media without changing eligibility or reading photo tags by default."""

import threading

from PIL import Image
from PySide6.QtCore import Qt

from je_file_tree.core.media_breakdown import group_media
from je_file_tree.core.media_distribution import Issue, MediaFile
from je_file_tree.core.node import Node
from je_file_tree.core.review_queue import Source
from je_file_tree.core.scanner import scan
from je_file_tree.gui.media_distribution import MediaDialog
from test_gui import _wait, window as window  # noqa: PLC0414


def test_video_duration_edges_unknowns_and_group_totals():
    files = [MediaFile(Node(f"{i}.mp4", False, size=10), (32, 32), duration=seconds, codec=codec)
             for i, (seconds, codec) in enumerate(((0, ""), (59.9, "H264"), (60, "h264"),
                                                   (300, "VP9"), (1800, "VP9"), (3600, "VP9")))]
    files.extend([MediaFile(Node("alias.mp4", False), issue=Issue.DUPLICATE),
                  MediaFile(Node("stale.mp4", False), issue=Issue.CHANGED),
                  MediaFile(Node("photo.jpg", False), (32, 32))])
    cancel = threading.Event()
    durations = group_media(files, "media_survey_duration", cancel)
    assert {r.value: r.count for r in durations} == {None: 1, 0: 1, 1: 1, 2: 1, 3: 1, 4: 1}
    codecs = group_media(files, "media_survey_codec", cancel)
    assert {r.value: r.size for r in codecs} == {None: 10, "h264": 20, "vp9": 30}
    assert [f for r in codecs for f in r.files] == files[:6]
    cancel.set()
    assert group_media(files, "column_folder", cancel) is None


def test_folder_drilldown_and_opt_in_photo_tags(qapp, window, tmp_path, monkeypatch):
    from je_file_tree import media_properties

    exif = Image.Exif()
    exif[271], exif[272], exif[36867] = "Maker", "Model", "2025:08:12 12:34:56"
    for name in ("A", "B"):
        folder = tmp_path / name / "same"
        folder.mkdir(parents=True)
        Image.new("RGB", (20, 10)).save(folder / "photo.jpg", exif=exif if name == "A" else b"")
    root = scan(tmp_path).root
    original = media_properties.photo_tags
    calls = []

    def read(node):
        calls.append(threading.get_ident())
        return original(node)

    monkeypatch.setattr(media_properties, "photo_tags", read)
    dialog = MediaDialog(root, "MB", partial=False, parent=window)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        dialog.show()
        dialog.read.click()
        _wait(qapp, lambda: dialog.distribution is not None)
        dialog.tabs.setCurrentIndex(4)
        _wait(qapp, lambda: dialog.breakdown.rowCount() == 2)
        rows = dialog.breakdown.rows()
        assert {r.value for r in rows} == {str(tmp_path / part / "same") for part in ("A", "B")}
        assert sum(r.size for r in rows) == root.size and not calls
        dialog.tabs.currentWidget().table.selectRow(0)
        dialog.details.click()
        assert dialog.files.rowCount() == 1
        dialog._back()
        for key, expected in (("property_camera", "Maker Model"), ("property_taken", "2025-08-12")):
            dialog.group_by.setCurrentIndex(dialog.group_by.findData(key))
            _wait(qapp, lambda: dialog.group_worker is None)
            assert {r.value for r in dialog.breakdown.rows()} == {None, expected}
        assert calls and threading.get_ident() not in calls
        queued = []
        monkeypatch.setattr(window.review_queue, "add", lambda nodes, source: queued.append((nodes, source)))
        row = next(i for i, group in enumerate(dialog.breakdown.rows()) if group.value == "2025-08-12")
        dialog.group_page.table.selectRow(row)
        dialog.details.click()
        dialog.file_table.selectRow(0)
        dialog.queue_button.click()
        expected = next(node for node in root.iter_files() if node.parent.parent.name == "A")
        assert queued == [([expected], Source.MEDIA)]
        assert (tmp_path / "A/same/photo.jpg").is_file()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_switch_and_close_discard_late_photo_reads(qapp, window, tmp_path, monkeypatch):
    from je_file_tree import media_properties

    Image.new("RGB", (20, 10)).save(tmp_path / "photo.jpg")
    started, release = threading.Event(), threading.Event()

    def delayed(_node):
        started.set()
        release.wait(5)
        return {"camera": "Stale"}

    monkeypatch.setattr(media_properties, "photo_tags", delayed)
    dialog = MediaDialog(scan(tmp_path).root, "MB", partial=False, parent=window)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        dialog.show()
        dialog.read.click()
        _wait(qapp, lambda: dialog.distribution is not None)
        dialog.tabs.setCurrentWidget(dialog.group_page)
        dialog.group_by.setCurrentIndex(dialog.group_by.findData("property_camera"))
        _wait(qapp, started.is_set)
        worker = dialog.group_worker
        dialog.group_by.setCurrentIndex(dialog.group_by.findData("column_modified"))
        assert worker.cancel.is_set() and not dialog.details.isEnabled()
        release.set()
        _wait(qapp, lambda: dialog.group_worker is None)
        assert dialog.breakdown.row_at(0).value != "Stale"
        for close in (False, True):
            started.clear()
            release.clear()
            dialog.group_by.setCurrentIndex(dialog.group_by.findData("property_camera"))
            _wait(qapp, started.is_set)
            worker = dialog.group_worker
            if close:
                dialog.reject()
                assert dialog.isVisible()
            else:
                dialog.group_stop.click()
            assert worker.cancel.is_set()
            release.set()
            _wait(qapp, lambda close=close: not dialog.isVisible() if close else dialog.group_worker is None)
            assert not dialog.breakdown.rowCount()
            if not close:
                dialog.group_by.setCurrentIndex(0)
                _wait(qapp, lambda: dialog.group_worker is None)
    finally:
        release.set()
        dialog.shutdown()
        dialog.deleteLater()


def test_changed_photo_excluded_and_edit_date_never_used_for_capture(tmp_path):
    from je_file_tree.media_properties import photo_tags

    exif = Image.Exif()
    exif[306] = "2020:01:01 12:00:00"
    path = tmp_path / "edited.jpg"
    Image.new("RGB", (10, 10)).save(path, exif=exif)
    node, = scan(tmp_path).root.children
    entries = [MediaFile(node, (10, 10))]
    cancel = threading.Event()
    group, = group_media(entries, "property_taken", cancel, photo_tags)
    assert group.value is None
    path.write_bytes(b"changed after survey")
    skipped = []
    assert group_media(entries, "property_camera", cancel, photo_tags, skipped.append) == []
    assert skipped == [node]
