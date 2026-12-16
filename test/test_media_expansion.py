"""Session cache, selective retries, bounded concurrency and user-initiated media previews."""

import io
from dataclasses import replace
import struct
import sys
import threading
from types import SimpleNamespace

from PIL import Image
from PySide6.QtCore import Qt

from test_gui import _wait, window as window  # noqa: PLC0414
from test_similar_media import box, mkv, mp4
from je_file_tree import video_probe
from je_file_tree.core import media_readers
from je_file_tree.core.media_cache import MediaCache
from je_file_tree.core.media_distribution import Issue, MediaFile, MediaReaders, media_distribution
from je_file_tree.core.media_info import video_header
from je_file_tree.core.scanner import scan
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.gui.i18n import tr


def test_cache_tracks_identity_suffix_version_and_fresh_node(tmp_path):
    path = tmp_path / "item.png"
    path.write_bytes(b"data")
    cache = MediaCache(2)
    reads = []
    totals = []

    def picture(stream, _size, suffix, _cancel):
        reads.append((stream.read(), suffix))
        return 80, 40

    readers = MediaReaders(picture, None, cache, on_total=totals.append)
    cancel = threading.Event()
    root = scan(tmp_path).root
    first = media_distribution(root, readers, cancel)
    fresh = scan(tmp_path).root
    second = media_distribution(fresh, readers, cancel)
    assert totals == [1, 1] and len(reads) == 1 and not first.cached and second.cached == 1
    assert second.entries[0].node is fresh.children[0] and second.entries[0].node is not first.entries[0].node
    version = replace(readers, version=readers.version + 1)
    assert not media_distribution(root, version, cancel).cached
    assert cache.lookup(replace(root.children[0], name="item.jpg"), readers.version) is None
    path.write_bytes(b"replaced")
    changed = media_distribution(root, readers, cancel)
    assert not changed.sizes and changed.entries[0].issue == Issue.CHANGED
    assert changed.formats[0].attempts == 0 and changed.formats[0].rate < 0
    assert not media_distribution(scan(tmp_path).root, readers, cancel).cached
    assert reads == [(b"data", ".png"), (b"data", ".png"), (b"replaced", ".png")]
    assert cache.lookup(root.children[0], readers.version) is None


def test_explicit_retry_bypasses_cached_diagnosis_and_survives_cancel(tmp_path):
    (tmp_path / "bad.png").write_bytes(b"data")
    root = scan(tmp_path).root
    calls = []

    def probe(*_args):
        calls.append(True)
        if len(calls) == 1:
            raise ValueError
        return 30, 20

    readers = MediaReaders(probe, None, MediaCache())
    cancel = threading.Event()
    first = media_distribution(root, readers, cancel)
    assert first.can_retry and media_distribution(root, readers, cancel).cached == 1
    cancel.set()
    assert media_distribution(root, readers, cancel, previous=first) is None
    cancel.clear()
    retry = media_distribution(root, readers, cancel, previous=first)
    assert retry.read == 1 and len(calls) == 2
    assert first.formats[0].rate == 0 and retry.formats[0].rate == 1
    assert media_distribution(root, readers, cancel).entries[0].resolution == (30, 20)


def test_device_or_manual_reader_limits(tmp_path, monkeypatch):
    root = scan(tmp_path).root
    monkeypatch.setattr(media_readers.os, "cpu_count", lambda: 16)
    for kind, workers in (("hdd", 1), ("nvme", 4), ("network", 2), ("usb", 2), ("unknown", 2)):
        monkeypatch.setattr(media_readers, "storage_kind", lambda _, kind=kind, **_kw: kind)
        assert media_readers.reader_count(root) == workers
    assert media_readers.reader_count(root, 1000) == 8
    assert media_readers.reader_count(root, -2) == 1


def test_video_metadata_parse_and_bounded_fallback(monkeypatch):
    mvhd = box(b"mvhd", struct.pack(">IIIII", 0, 0, 0, 1000, 83000))
    tkhd = box(b"tkhd", bytes(76) + struct.pack(">II", 1280 << 16, 720 << 16))
    stsd = box(b"stsd", struct.pack(">III4s", 0, 1, 8, b"avc1"))
    mdia = box(b"mdia", box(b"minf", box(b"stbl", stsd)))
    data = box(b"moov", mvhd + box(b"trak", tkhd + mdia))
    parsed = video_header(io.BytesIO(data), len(data), ".mp4")
    assert (parsed.codec, parsed.duration, parsed.width, parsed.height) == ("avc1", 83, 1280, 720)
    data = mkv(125, 1280, 720)
    assert video_header(io.BytesIO(data), len(data), ".mkv").duration == 125
    captured = []
    monkeypatch.setattr(video_probe, "_program", lambda _path: sys.executable)

    def fake_run(_program, data, _cancel, *, timeout):
        captured.append((timeout, len(data)))
        return b'{"streams":[{"width":480,"height":240,"codec_name":"h264"}],"format":{"duration":"62.5"}}'

    monkeypatch.setattr(video_probe, "_run", fake_run)
    fallback = video_probe.probe_video_info(io.BytesIO(b"bounded"), 7, threading.Event(), extended=True)
    assert captured == [(15, 7)] and (fallback.duration, fallback.codec) == (62.5, "h264")


def test_filter_selection_preview_and_cache_reuse(qapp, window, tmp_path, monkeypatch):
    Image.new("RGB", (40, 20)).save(tmp_path / "picture.png")
    (tmp_path / "movie.mp4").write_bytes(mp4(30, 640, 480, late=True))
    source = scan(tmp_path).root
    dialog = MediaDialog(source, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    try:
        dialog.readers.setCurrentIndex(dialog.readers.findData(1))
        dialog.read.click()
        worker = dialog.worker
        _wait(qapp, lambda: dialog.worker is None)
        assert worker.workers == 1 and worker.total == worker.completed == 2
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.distribution.cached == 2
        dialog.all_files.click()
        assert dialog.files.rowCount() == 2
        dialog.kind.setCurrentIndex(dialog.kind.findData("video"))
        assert dialog.files.rowCount() == 1 and dialog.files.index(0, 6).data() == "MP4"
        assert dialog.files.index(0, 7).data() == "30 s"
        dialog.file_table.selectRow(0)
        assert dialog.trash.isEnabled()
        dialog.filter.setText("missing")
        assert not dialog.trash.isEnabled() and not dialog._selected_files()
        dialog.filter.clear()
        dialog.kind.setCurrentIndex(dialog.kind.findData("images"))
        dialog.filter.setText("40x20")
        _wait(qapp, lambda: dialog.files.rowCount() == 1)
        dialog.file_table.selectRow(0)
        dialog.inspect_file.click()
        _wait(qapp, lambda: dialog.preview._current is None)
        assert dialog.preview.pixmap().width() == 40
        opened = []
        monkeypatch.setattr("je_file_tree.gui.file_actions.reveal_in_file_manager", opened.append)
        dialog.reveal.click()
        assert opened == [str(tmp_path / "picture.png")]
        (tmp_path / "picture.png").write_bytes(b"unrelated")
        dialog.inspect_file.click()
        _wait(qapp, lambda: dialog.preview._current is None)
        assert dialog.preview.text() == tr("preview_failed")
        dialog.back.click()
        assert dialog.preview.isHidden() and not dialog.requested_trash
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_interrupted_large_filter_cannot_republish_hidden_rows(qapp, window, tmp_path):
    (tmp_path / "photo.png").touch()
    root = scan(tmp_path).root
    dialog = MediaDialog(root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    try:
        dialog.show()
        entry = MediaFile(root.children[0], (100, 100))
        dialog._open_source([entry] * 30_000, "")
        dialog.file_table.selectRow(0)
        assert dialog.trash.isEnabled()
        dialog.filter.setText("photo.png")
        dialog._filter_files()
        assert dialog._more.isActive() and not dialog.trash.isEnabled()
        dialog.filter.setText("nomatch")
        _wait(qapp, lambda: not dialog._more.isActive() and not dialog._debounce.isActive())
        assert not dialog._selected_files() and not dialog.files.rowCount()
        dialog.filter.setText("photo.png")
        dialog._filter_files()
        dialog.back.click()
        assert not dialog._more.isActive() and not dialog.files.rowCount()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_video_preview_uses_guarded_worker_and_ignores_late_reply(qapp, window, tmp_path, monkeypatch):
    (tmp_path / "film.mp4").write_bytes(mp4(30, 640, 480))
    root = scan(tmp_path).root
    pending = threading.Event()

    def thumbnail(node, cancel):
        assert node is root.children[0] and threading.current_thread() is not threading.main_thread()
        pending.set()
        assert cancel.wait(5)

    monkeypatch.setitem(sys.modules, "je_file_tree.duplicate_video", SimpleNamespace(video_thumbnail=thumbnail))
    dialog = MediaDialog(root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    try:
        dialog.show()
        from je_file_tree.gui.i18n import format_duration

        dialog._open_source([MediaFile(root.children[0], (640, 480), duration=83)], "video")
        dialog.filter.setText(format_duration(83))
        dialog._filter_files()
        assert dialog.files.rowCount() == 1
        dialog.file_table.selectRow(0)
        dialog.inspect_file.click()
        _wait(qapp, pending.is_set)
        dialog.file_table.clearSelection()
        _wait(qapp, lambda: dialog.preview._current is None)
        assert dialog.preview.isHidden() and not dialog.trash.isEnabled()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_format_report_times_verified_reads_and_opens_diagnostics(qapp, window, tmp_path):
    from je_file_tree.core.media_distribution import VectorCanvas

    for name in ("good.PNG", "bad.png", "gone.png", "logo.svg"):
        (tmp_path / name).write_bytes(name.encode())

    def picture(stream, size, suffix, cancel):
        if suffix == ".svg":
            return VectorCanvas("", "", None, None)
        if stream.read().startswith(b"bad"):
            raise ValueError
        return 60, 40

    root = scan(tmp_path).root
    (tmp_path / "gone.png").unlink()
    readers = MediaReaders(picture, None, MediaCache())
    result = media_distribution(root, readers, threading.Event())
    reports = {row.suffix: row for row in result.formats}
    png = reports[".png"]
    assert png.attempts == 3 and png.success == 1 and png.cached == 0 and png.elapsed_ns > 0
    assert reports[".svg"].success == 1
    warm = media_distribution(root, readers, threading.Event())
    assert {row.suffix: row.cached for row in warm.formats} == {".png": 2, ".svg": 1}
    dialog = MediaDialog(root, "MB", partial=False, parent=window)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        dialog.show()
        dialog._display(result)
        dialog.tabs.setCurrentWidget(dialog.format_table)
        dialog._open_all()
        dialog._back()
        assert dialog.tabs.currentWidget() is dialog.format_table
        dialog.format_table.sortByColumn(1, Qt.DescendingOrder)
        dialog.format_table.selectRow(0)
        assert dialog.formats.index(0, 2).data() == "33.3 %"
        dialog.details.click()
        assert dialog.tabs.currentWidget() is dialog.issue_table
        assert {dialog.issues.row_at(i).node.name for i in range(dialog.issues.rowCount())} == {
            "good.PNG", "bad.png", "gone.png"}
        dialog._display(warm)
        assert dialog.issues.rowCount() == 4
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_quick_video_headers_defer_ffprobe_without_poisoning_full_scan(tmp_path):
    (tmp_path / "native.mp4").write_bytes(mp4(12, 640, 360))
    (tmp_path / "other.ts").write_bytes(b"video trailer")
    root = scan(tmp_path).root
    calls = []

    def fallback(stream, size, cancel):
        calls.append(stream.read())
        return (800, 600)

    full = MediaReaders(None, fallback, MediaCache())
    quick = replace(full, quick=True)
    stop = threading.Event()
    first = media_distribution(root, quick, stop)
    assert not calls and first.read == first.unknown == 1 and first.failed == 0
    assert first.can_retry and any(e.issue == Issue.DEFERRED for e in first.entries)
    assert sum(b.size for b in first.sizes) == root.size
    complete = media_distribution(root, full, stop)
    assert calls == [b"video trailer"] and complete.read == 2 and complete.cached == 1
    warm = media_distribution(root, quick, stop)
    assert warm.cached == 2 and warm == complete and len(calls) == 1
    (tmp_path / "other.ts").write_bytes(b"changed")
    changed = media_distribution(root, quick, stop)
    assert any(e.issue == Issue.CHANGED for e in changed.entries) and len(calls) == 1


def test_quick_retry_runs_full_for_deferred_video_only(window, qapp, tmp_path, monkeypatch):
    from je_file_tree.gui import media_distribution as gui

    (tmp_path / "native.mp4").write_bytes(mp4(12, 640, 360))
    (tmp_path / "other.ts").write_bytes(b"video trailer")
    calls = []

    def probe(stream, size, cancel):
        calls.append(stream.read())
        return (800, 600)

    monkeypatch.setattr(gui, "probe_video", probe)
    dialog = MediaDialog(scan(tmp_path).root, "MB", partial=False, parent=window)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        dialog.show()
        assert not dialog.mode.currentData()
        dialog.mode.setCurrentIndex(dialog.mode.findData(True))
        dialog.read.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert not calls and dialog.distribution.can_retry
        assert dialog.retry.text() == tr("media_retry_full")
        dialog.retry.click()
        _wait(qapp, lambda: dialog.worker is None)
        assert calls == [b"video trailer"] and dialog.distribution.read == 2
        assert not dialog.retry.isEnabled()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_quick_survey_never_inherits_failed_full_video_diagnosis(tmp_path):
    (tmp_path / "clip.ts").write_bytes(b"unresolved")
    root = scan(tmp_path).root
    calls = []

    def fail(*args):
        calls.append(1)
        raise ValueError

    readers = MediaReaders(None, fail, MediaCache())
    stop = threading.Event()
    result = media_distribution(root, readers, stop)
    assert result.entries[0].issue == Issue.HEADER
    quick = media_distribution(root, replace(readers, quick=True), stop)
    assert not quick.cached and quick.entries[0].issue == Issue.DEFERRED and calls == [1]
    assert media_distribution(root, readers, stop).cached == 1
    absent = media_distribution(root, MediaReaders(None, None), stop)
    assert absent.entries[0].issue == Issue.FFPROBE
