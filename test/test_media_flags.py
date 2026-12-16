"""Media flags come only from measured values; the export lists every surveyed file, failures included."""

from __future__ import annotations

import csv

from test_gui import window as window  # noqa: PLC0414

from je_file_tree.core.media_distribution import Issue, MediaFile
from je_file_tree.core.media_flags import LARGE_PICTURE, bitrate, export_media, media_flags
from je_file_tree.core.node import Node


def _entry(name: str, size: int, *, root_name: str = "owned-media", **values) -> MediaFile:
    root = Node(root_name, True, children=[])
    return MediaFile(Node(name, False, size=size, parent=root), **values)


def test_flags_use_the_long_side_orientation_length_and_whole_file_bit_rate():
    portrait_4k = _entry("clip.mp4", 150_000_000 * 60 // 8, resolution=(2160, 3840), duration=60.0)
    assert media_flags(portrait_4k) == ("4k", "portrait", "high_bitrate")
    assert bitrate(portrait_4k) == 150_000_000
    calm_4k = _entry("calm.mp4", 50_000_000 * 60 // 8, resolution=(3840, 2160), duration=60.0)
    assert media_flags(calm_4k) == ("4k", "landscape"), "50 Mbit/s is ordinary for 4K"
    hd_heavy = _entry("hd.mkv", 60_000_000 * 4000 // 8, resolution=(1920, 1080), duration=4000.0)
    assert media_flags(hd_heavy) == ("landscape", "long", "high_bitrate")
    eight = _entry("pano.jpg", LARGE_PICTURE, resolution=(8000, 8000))
    assert media_flags(eight) == ("8k", "square", "large_picture") and bitrate(eight) is None
    assert media_flags(_entry("broken.mp4", 10, issue=Issue.MALFORMED)) == ()
    assert bitrate(_entry("still.mp4", 10, resolution=(640, 480))) is None, "no length, no bit rate"


def test_export_writes_failures_with_reasons_and_neutralises_formulas(tmp_path):
    entries = [_entry("cmd.jpg", 2048, root_name="=formula", resolution=(4000, 3000)),
               _entry("denied.mp4", 4096, issue=Issue.DENIED),
               _entry("film.mp4", 8_000_000, resolution=(1280, 720), duration=10.0, codec="h264")]
    target = tmp_path / "media.csv"
    assert export_media(entries, target) == 3
    with target.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["path"].startswith("'") and rows[0]["flags"] == "4k landscape"
    assert rows[1]["status"] == "failure" and rows[1]["reason"] == "denied" and rows[1]["retryable"] == "yes"
    assert rows[2]["bitrate_bps"] == "6400000" and rows[2]["codec"] == "h264" and rows[2]["duration_s"] == "10.000"
    assert not list(tmp_path.glob(".file-tree-*")), "the temporary sibling is moved into place"


def test_dialog_filters_by_flag_and_exports_every_surveyed_file(qapp, window, tmp_path, monkeypatch):
    from PIL import Image
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog

    from je_file_tree.core.scanner import scan
    from je_file_tree.gui.media_distribution import MediaDialog
    from test_gui import _wait

    Image.new("RGB", (40, 20)).save(tmp_path / "wide.png")
    Image.new("RGB", (20, 40)).save(tmp_path / "tall.png")
    target = tmp_path / "out" / "media.csv"
    target.parent.mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    dialog = MediaDialog(scan(tmp_path).root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    try:
        assert not dialog.export.isEnabled()
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.export.isEnabled()
        dialog.all_files.click()
        dialog.kind.setCurrentIndex(dialog.kind.findData("flag:portrait"))
        _wait(qapp, lambda: not dialog._more.isActive())
        assert dialog.files.rowCount() == 1 and dialog.files.row_at(0).node.name == "tall.png"
        dialog.export.click()
        _wait(qapp, target.exists)
        with target.open(encoding="utf-8-sig", newline="") as stream:
            names = sorted(row["path"].replace("\\", "/").rsplit("/", 1)[-1] for row in csv.DictReader(stream))
        assert names == ["tall.png", "wide.png"]
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_failed_reads_keep_the_reported_error_and_export_it(tmp_path):
    from je_file_tree.core.media_distribution import error_text

    entry = _entry("denied.mp4", 4096, issue=Issue.DENIED,
                   error=error_text(PermissionError(13, "Access is denied", "denied.mp4")))
    assert entry.error.startswith("PermissionError:") and "Access is denied" in entry.error
    assert error_text(ValueError("x" * 400)).endswith("x") and len(error_text(ValueError("x" * 400))) == 300
    target = tmp_path / "media.csv"
    export_media([entry], target)
    with target.open(encoding="utf-8-sig", newline="") as stream:
        assert next(csv.DictReader(stream))["error"] == entry.error


def test_a_damaged_picture_reports_its_parser_error(tmp_path):
    import threading

    from je_file_tree.core.media_cache import MediaCache
    from je_file_tree.core.media_distribution import MediaReaders, media_distribution
    from je_file_tree.core.scanner import scan

    def picture(_stream, _size, _suffix, _cancel):
        raise ValueError("bad IHDR chunk length")

    (tmp_path / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 40)
    result = media_distribution(scan(tmp_path).root, MediaReaders(picture, None, MediaCache()), threading.Event())
    entry, = result.entries
    assert entry.issue is not None and entry.error == "ValueError: bad IHDR chunk length"


def test_thumbnail_memory_is_bounded_and_can_be_cleared(qapp, window, tmp_path, monkeypatch):
    from PySide6.QtGui import QIcon, QPixmap

    from je_file_tree.core.scanner import scan
    from je_file_tree.gui import media_gallery
    from je_file_tree.gui.media_distribution import MediaDialog

    (tmp_path / "a.png").write_bytes(b"x")
    dialog = MediaDialog(scan(tmp_path).root, "auto", partial=False, parent=window)
    gallery = dialog.gallery
    try:
        size = gallery.iconSize()
        per_icon = size.width() * size.height() * 4
        monkeypatch.setattr(media_gallery, "MAX_ICON_BYTES", per_icon * 3)
        pixmap = QPixmap(size)
        for number in range(5):
            gallery.remember(f"entry{number}", QIcon(pixmap))
        assert list(gallery._icons) == ["entry2", "entry3", "entry4"], "the oldest leave first"
        assert gallery.cache_bytes() == per_icon * 3
        gallery.clear_cache()
        assert not gallery._icons and gallery.cache_bytes() == 0
        assert "0" in gallery.clear_thumbnails.toolTip()
    finally:
        dialog.reject()
        dialog.deleteLater()
