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
