"""Media surveys stay opt-in and account only bounded, stable reads."""

from __future__ import annotations

import os
import threading

import pytest
from PySide6.QtCore import Qt
from PIL import Image

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_similar_media import mp4
from je_file_tree.core import media_distribution as media
from je_file_tree.core.scanner import scan
from je_file_tree.gui import media_distribution as gui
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
    monkeypatch.setattr(media, "read_preview", lambda *_: pytest.fail("oversize source opened"))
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
