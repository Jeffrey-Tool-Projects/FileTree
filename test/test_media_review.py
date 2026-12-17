"""Regressions for media review, ambiguous ownership and irregular disk observations."""

from __future__ import annotations

import threading
from types import SimpleNamespace

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QTableView, QWidget

from je_file_tree.core.forecast import Sample, forecast
from je_file_tree.core.media_distribution import MediaFile
from je_file_tree.core.node import Node
from je_file_tree.core.similar_photos import PhotoSignature, group_similar
from je_file_tree.core.storage_attribution import AppUsage, StoragePart
from je_file_tree.core.storage_growth import Growth, GrowthReport, application_changes
from je_file_tree.gui.media_distribution import MediaFilesModel
from je_file_tree.gui.media_gallery import Gallery
from je_file_tree.media_properties import _video


def test_failed_thumbnails_settle_even_when_more_than_128_tiles_fit(qapp, monkeypatch):
    parent = QWidget()
    parent.file_table = QTableView(parent)
    parent.files = MediaFilesModel(parent)
    parent.file_table.setModel(parent.files)
    grid = Gallery(parent)
    grid.setGridSize(QSize(20, 20))
    grid.resize(600, 400)
    entries = [MediaFile(Node(f"{i}.jpg", False)) for i in range(256)]
    parent.files.set_rows(entries)
    monkeypatch.setattr(grid, "isVisible", lambda: True)
    monkeypatch.setattr(grid, "_next", lambda: None)
    try:
        # Simulate a full repaint before each reply, even on a failed read.
        completed = set()
        for _ in range(len(entries) + 1):
            for row, entry in enumerate(entries):
                grid.icon(entry, parent.files.index(row, 0))
            if not grid._pending:
                break
            entry, grid._active_index = grid._pending.popitem(last=False)
            assert entry not in completed
            completed.add(entry)
            grid._active = SimpleNamespace(entry=entry, image=None, cancel=threading.Event(), deleteLater=lambda: None)
            grid._ready(grid._active)
        assert completed == set(entries)
        assert not grid._pending
        parent.files.set_rows([])
        assert not grid._icons
    finally:
        grid.stop()
        parent.deleteLater()


def test_video_properties_ignore_attached_art_and_timed_thumbnails():
    art = [{"codec_type": "video", "codec_name": "mjpeg", "disposition": {flag: 1}}
           for flag in ("attached_pic", "timed_thumbnails", "still_image")]
    assert not _video({"streams": art})["video"]
    streams = [*art, {"codec_type": "audio", "codec_name": "aac"},
               {"codec_type": "video", "codec_name": "hevc", "color_transfer": "smpte2084", "avg_frame_rate": "30"}]
    result = _video({"streams": streams})
    assert (result["audio"], result["video"], result["hdr"], result["fps"]) == ("aac", "hevc", "PQ", "30")


def test_growth_in_shared_folder_does_not_imply_zero():
    folder, sibling = Node("Product", True), Node("Other", True)
    disk = Node("image.vhdx", False, parent=folder)
    apps = [AppUsage(name, 0, 0, 0, 0, [StoragePart(node, name, kind)]) for name, node, kind in (
        ("Product", folder, "storage_binary"), ("VM", disk, "storage_vm"), ("Other", sibling, "storage_binary"))]
    report = GrowthReport(1, 2, 1024, [Growth(folder, 0, 1024, ())])
    assert application_changes(apps, report, threading.Event()) == {"Other": 0}


def test_surge_accounts_for_time_between_readings():
    samples = [Sample(hour * 3600, (10 << 30) + hour * (128 << 20), 100 << 30) for hour in (*range(169), 192)]
    result = forecast(samples, samples[-1].when)
    assert result.consistent and not result.surge
    samples[-1] = Sample(samples[-1].when, 75 << 30, 100 << 30)
    assert forecast(samples, samples[-1].when).surge
    samples.append(Sample(samples[-1].when, 99 << 30, 100 << 30))
    assert not forecast(samples, samples[-1].when).surge


def test_variant_distance_independent_of_threshold():
    signatures = [PhotoSignature(Node("a", False), 0, (1,)), PhotoSignature(Node("b", False), 1)]
    for distance in (0, 1, 4):
        assert group_similar(signatures, distance)[0].distances == [0, 0]


def test_repaint_after_reset_queues_replacement_while_cancelled_thumbnail_drains(qapp, monkeypatch):
    parent = QWidget()
    parent.file_table = QTableView(parent)
    parent.files = MediaFilesModel(parent)
    parent.file_table.setModel(parent.files)
    grid = Gallery(parent)
    entry = MediaFile(Node("kept.png", False))
    parent.files.set_rows([entry])
    monkeypatch.setattr(grid, "isVisible", lambda: True)
    monkeypatch.setattr(grid, "_next", lambda: None)
    worker = SimpleNamespace(entry=entry, image=None, cancel=threading.Event(), deleteLater=lambda: None)
    try:
        grid._active = worker
        grid.icon(entry, parent.files.index(0, 0))
        assert not grid._pending
        parent.files.set_rows([])
        assert worker.cancel.is_set()
        parent.files.set_rows([entry])
        for _ in range(2):
            grid.icon(entry, parent.files.index(0, 0))
        grid._ready(worker)
        assert not grid._icons
        assert list(grid._pending) == [entry]
        assert grid._pending[entry].isValid()
    finally:
        grid.stop()
        parent.deleteLater()
