"""Burst candidates need camera, capture time and visual evidence, never file timestamps."""

import threading

import pytest
from PIL import Image, ImageDraw
from PIL.ExifTags import Base, IFD
from PySide6.QtCore import Qt

from je_file_tree.core.scanner import scan
from je_file_tree.core.similar_photos import PhotoSearchCancelledError
from je_file_tree.gui.copy_comparison import CopyComparison
from je_file_tree.gui.duplicates_panel import DuplicatesPanel
from je_file_tree.photo_reader import find_similar_photos
from test_dupe_next import assert_review_only
from test_duplicate_expansion import _search


def _shot(path, when, fraction="", *, model="Camera", zone="+08:00", nested=False, reverse=False):
    image = Image.new("RGB", (64, 64), "black")
    draw = ImageDraw.Draw(image)
    draw.rectangle((32, 0, 63, 63) if reverse else (0, 0, 31, 63), fill="white")
    exif = Image.Exif()
    exif[Base.Make], exif[Base.Model] = "Maker", model
    exif[Base.DateTime] = "2026:01:01 00:00:00"
    tags = {Base.DateTimeOriginal: when, Base.OffsetTimeOriginal: zone}
    if fraction:
        tags[Base.SubsecTimeOriginal] = fraction
    if nested:
        exif[IFD.Exif] = tags
    else:
        exif.update(tags)
    image.save(path, exif=exif)


def test_capture_sequence_crosses_midnight_but_respects_subseconds_and_metadata(tmp_path):
    _shot(tmp_path / "b.jpg", "2025:12:31 23:59:59", "50", nested=True)
    _shot(tmp_path / "a.jpg", "2026:01:01 00:00:01", "5")
    _shot(tmp_path / "gap.jpg", "2026:01:01 00:00:03", "501")
    _shot(tmp_path / "zone.jpg", "2026:01:01 00:00:01", zone="+09:00")
    _shot(tmp_path / "other.jpg", "2026:01:01 00:00:01", model="Other")
    _shot(tmp_path / "invalid.jpg", "2026:02:30 00:00:01")
    _shot(tmp_path / "missing.jpg", "", model="")
    _shot(tmp_path / "malformed.jpg", "2026:01:01 00:00:01", "foo")
    result = find_similar_photos(scan(tmp_path).root, min_size=1, bursts=True)
    group, = result.groups
    assert [node.name for node in group.files] == ["b.jpg", "a.jpg"]
    assert result.skipped == 3 and result.files_read == 5
    assert len(result.thumbnails) == 2
    assert all(result.quality[n].capture.camera == "Maker Camera" for n in group.files)


def test_burst_requires_visual_match_and_honors_cancellation(tmp_path):
    _shot(tmp_path / "same.jpg", "2026:01:01 00:00:01")
    _shot(tmp_path / "other.jpg", "2026:01:01 00:00:02", reverse=True)
    root = scan(tmp_path).root
    assert not find_similar_photos(root, min_size=1, distance=0, bursts=True).groups
    cancel = threading.Event()
    with pytest.raises(PhotoSearchCancelledError):
        find_similar_photos(root, min_size=1, bursts=True, cancel=cancel, progress=lambda *_: cancel.set())


def test_burst_review_shows_recorded_evidence_without_keeper(tmp_path, qapp):
    for number in range(3):
        _shot(tmp_path / f"{number}.jpg", f"2026:01:01 00:00:0{number}")
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        assert panel.kind.findData("bursts") >= 0
        _search(panel, "bursts", qapp)
        index = panel.model.index(0, 0, panel.model.index(0, 0))
        assert index.isValid()
        panel.view.setCurrentIndex(index)
        assert_review_only(panel)
        dialog = CopyComparison(index, "auto", panel, exact=False, quality=panel._photos.quality)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        dialog.three.click()
        assert [m.position.value() for m in dialog.members] == [1, 2, 3]
        assert all("Maker Camera" in m.description.toPlainText().splitlines()[1] for m in dialog.members)
        assert "2026-01-01 00:00:00" in dialog.left.description.toPlainText()
        assert "+08:00" in dialog.left.description.toPlainText()
        assert not dialog.choice.isValid()
        dialog.reject()
        dialog.shutdown()
    finally:
        panel.stop(wait=True)
        panel.close()


def test_bursts_separate_recorded_camera_bodies_and_keep_serial_private(tmp_path):
    for n, serial in enumerate(("body-alpha", "body-beta", "body-alpha")):
        exif = Image.Exif()
        exif[Base.Model] = "Camera"
        exif[IFD.Exif] = {Base.DateTimeOriginal: f"2026:01:01 00:00:0{n}", Base.BodySerialNumber: serial}
        Image.new("RGB", (32, 32), "green").save(tmp_path / f"{n}.jpg", exif=exif)
    result = find_similar_photos(scan(tmp_path).root, min_size=1, bursts=True)
    group, = result.groups
    assert [node.name for node in group.files] == ["0.jpg", "2.jpg"]
    assert "body-alpha" not in repr(result.quality)


def test_burst_limit_counts_missing_capture_data(tmp_path, monkeypatch):
    for number in range(3):
        _shot(tmp_path / f"{number}.jpg", "")
    monkeypatch.setattr("je_file_tree.photo_reader.MAX_PHOTOS", 2)
    root = scan(tmp_path).root
    result = find_similar_photos(root, min_size=1, bursts=True)
    assert result.limited and result.skipped == 2
    assert not result.groups
    assert find_similar_photos(root, min_size=1).groups
