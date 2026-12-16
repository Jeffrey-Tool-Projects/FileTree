"""The same selected Nodes must be used by list, thumbnails and Trash review."""

import threading

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from je_file_tree.core.media_distribution import MediaFile
from je_file_tree.core.scanner import scan
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.media_properties import properties, _video
from test_gui import window as window, _wait  # noqa: PLC0414


def test_offscreen_gallery_selection_and_review(qapp, window, tmp_path):
    for name in ("one.png", "two.png"):
        Image.new("RGBA", (24, 16)).save(tmp_path / name)
    root = scan(tmp_path).root
    dialog = MediaDialog(root, "MB", partial=False, parent=window)
    dialog.show()
    grid = dialog.gallery
    try:
        dialog._open_source([MediaFile(node, (24, 16)) for node in root.children], "")
        grid.toggle.click()
        _wait(qapp, lambda: len(grid._icons) == 2)
        assert all(not icon.isNull() for icon in grid._icons.values())
        first = dialog.files.index(0, 0)
        QTest.mouseClick(grid.viewport(), Qt.LeftButton, pos=grid.visualRect(first).center())
        assert dialog._selected_files() == [dialog.files.row_at(0)]
        grid.check.click()
        assert len(dialog._selected_files()) == 2
        grid.info.click()
        _wait(qapp, lambda: grid._details is None)
        assert grid.caption.text().count("3∶2") == 2
        grid.toggle.click()
        assert len(dialog._selected_files()) == 2
        grid.toggle.click()
        dialog.filter.setText("two")
        assert not dialog.trash.isEnabled()
        _wait(qapp, lambda: dialog.files.rowCount() == 1)
        grid.check.click()
        dialog.trash.click()
        assert [n.name for n in dialog.requested_trash] == ["two.png"]
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_bounded_metadata_and_colour(tmp_path):
    image = Image.new("RGB", (30, 20))
    exif = Image.Exif()
    exif[272] = "Example"
    exif[306] = "2026:12:01"
    image.save(tmp_path / "one.jpg", exif=exif)
    node = scan(tmp_path).root.children[0]
    result = properties(MediaFile(node, (30, 20)), threading.Event())
    assert result["camera"] == "Example" and result["taken"] == "2026:12:01"
    details = _video({"streams": [{"codec_type": "audio", "codec_name": "aac"},
                                  {"codec_type": "video", "avg_frame_rate": "30000/1001",
                                   "color_transfer": "smpte2084"}], "format": {"bit_rate": "12000"}})
    assert details["audio"] == "aac" and details["hdr"] == "PQ"
    assert details["fps"] == "29.97" and details["bitrate"] == "12000 bit/s"
    assert "fps" not in _video({"streams": [{"codec_type": "video", "avg_frame_rate": "0/0"}]})


def test_animation_filter_metadata(tmp_path):
    from je_file_tree.picture_probe import animation_hint

    path = tmp_path / "frames.gif"
    Image.new("RGB", (16, 12), "red").save(path, save_all=True,
                                          append_images=[Image.new("RGB", (16, 12), "blue")])
    with path.open("rb") as stream:
        assert animation_hint(stream, ".gif")
    row = MediaFile(scan(tmp_path).root.children[0], (16, 12))
    assert properties(row, threading.Event())["frames"] == "2"


def test_gallery_scroll_cancels_departed_tile_and_prioritizes_final_view(qapp, window, tmp_path, monkeypatch):
    from je_file_tree.core.node import Node
    from je_file_tree.gui.media_preview import _Thumbnail

    started = []
    gate = threading.Event()

    def blocked(worker):
        started.append(worker.entry)
        if len(started) == 1:
            gate.wait(5)

    monkeypatch.setattr(_Thumbnail, "run", blocked)
    dialog = MediaDialog(scan(tmp_path).root, "MB", partial=False, parent=window)
    grid = dialog.gallery
    dialog.resize(820, 620)
    dialog.show()
    try:
        entries = [MediaFile(Node(f"picture{i:03}.png", False), (24, 16)) for i in range(96)]
        dialog._open_source(entries, "")
        grid.toggle.click()
        _wait(qapp, lambda: bool(started) and grid.verticalScrollBar().maximum() > 0)
        first = grid._active
        bar = grid.verticalScrollBar()
        for target in (bar.maximum() // 2, bar.maximum()):
            bar.setValue(target)
            grid.viewport().repaint()
            qapp.processEvents()
        assert first.cancel.is_set()
        gate.set()
        _wait(qapp, lambda: len(started) > 1 and not grid._pending and grid._active is None)
        visible = {dialog.files.row_at(i) for i in range(dialog.files.rowCount())
                   if grid.visualRect(dialog.files.index(i, 0)).intersects(grid.viewport().rect())}
        assert visible and started[0] not in visible
        assert set(started[1:]) == visible
        assert len(started) == len(visible) + 1
        bar.setValue(0)
        grid.viewport().repaint()
        assert grid._dispatch.isActive()
        dialog.shutdown(wait=False)
        grid.viewport().repaint()
        qapp.processEvents()
        assert not grid._dispatch.isActive() and not grid._pending and grid._active is None
    finally:
        gate.set()
        dialog.shutdown()
        dialog.deleteLater()
