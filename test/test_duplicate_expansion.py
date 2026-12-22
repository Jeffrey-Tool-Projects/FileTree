"""Scoped matching and recommendations never promote metadata to verified duplicate authority."""

from __future__ import annotations

import os
import subprocess
import threading

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox

from conftest import make_tree
from test_gui import _wait

from je_file_tree import duplicate_video
from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.duplicates import find_duplicates
from je_file_tree.core.duplicates_compare import ComparisonScope, METADATA_MODES, metadata_matches, recommend
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.similar_photos import MediaQuality, PhotoSearchCancelledError
from je_file_tree.duplicate_frame_search import similar_frames
from je_file_tree.gui import video_timeline
from je_file_tree.gui.copy_comparison import CopyComparison
from je_file_tree.gui.duplicate_scope import ScopeDialog
from je_file_tree.gui.duplicates_panel import DuplicatesPanel


def _progress(*_args):
    return None


def _search(panel, mode, qapp):
    panel.kind.setCurrentIndex(panel.kind.findData(mode))
    panel.min_size.setCurrentIndex(0)
    panel.start()
    _wait(qapp, lambda: not panel.running)


def test_truncated_groups_keep_both_sides_and_never_show_singletons(tmp_path):
    make_tree(tmp_path, {"a": {"1.jpg": b"1", "2.jpg": b"2", "3.jpg": b"3"}, "b": {"4.jpg": b"4"}})
    scope = ComparisonScope("two_folders", str(tmp_path / "a"), str(tmp_path / "b"))
    nodes = sorted(scan(tmp_path).root.iter_files(), key=lambda n: n.name)
    assert scope.accepts(scope.sample(nodes, 2))
    assert len(scope.sample(nodes, 3)) == 3
    assert not scope.sample(nodes, 1)


def test_name_variants_and_hard_links_do_not_double_count(tmp_path):
    make_tree(tmp_path, {"a": {"Example.zip": b"x"}, "b": {"EXAMPLE (2).zip": b"y", "other.txt": b"x"}})
    os.link(tmp_path / "a/Example.zip", tmp_path / "a/alias.zip")
    root = scan(tmp_path).root
    cancel = threading.Event()
    for mode in ("same_size", "same_suffix"):
        result = metadata_matches(root, mode, 1, cancel, _progress)
        assert result.files_read == 3 and result.skipped == 1
        assert len(result.groups) == 1
    cancel.set()
    with pytest.raises(PhotoSearchCancelledError):
        metadata_matches(root, "same_name", 1, cancel, _progress)


def test_scoped_search_keeps_proofs_and_never_reads_outside_pair(tmp_path):
    make_tree(tmp_path, {"a": {"file": b"xx", "only": b"x", "also": b"x"}, "b": {"file": b"xx"},
                         "c": {"file": b"xx"}})
    root = scan(tmp_path).root
    scope = ComparisonScope("two_folders", str(tmp_path / "a"), str(tmp_path / "b"))
    subset = scope.search_root(root)
    assert len(list(subset.iter_files())) == 4
    exact = scope.filter(find_duplicates(subset, min_size=1))
    assert len(exact.groups) == 1
    group = exact.groups[0]
    assert group.kept is None and group.digest and set(group.proofs) == set(group.files)
    assert {n.parent.name for n in group.files} == {"a", "b"}
    assert all(n.is_in(root) for n in group.files)
    assert ComparisonScope("different_folders").accepts(group.files)
    assert not ComparisonScope("different_drives").accepts(group.files)
    with pytest.raises(ValueError):
        ComparisonScope("two_folders", str(tmp_path), str(tmp_path / "b")).search_root(root)
    with pytest.raises(ValueError):
        ComparisonScope("two_folders", str(tmp_path / "missing"), str(tmp_path / "b")).search_root(root)


def test_scope_dialog_rejects_overlap_and_folder_only_mode_is_read_only(qapp, tmp_path):
    make_tree(tmp_path, {"a": {"x": b"x"}, "b": {"x": b"x"}, "c": {"y": b"z"}})
    root = scan(tmp_path).root
    panel = DuplicatesPanel()
    panel.set_root(root)
    dialog = ScopeDialog(root, ComparisonScope("two_folders", str(tmp_path), str(tmp_path / "a")), panel)
    try:
        assert not dialog.buttons.button(QDialogButtonBox.Ok).isEnabled()
        dialog.original.setText(str(tmp_path / "b"))
        assert dialog.buttons.button(QDialogButtonBox.Ok).isEnabled()
        panel.scope = dialog.scope
        _search(panel, "folders", qapp)
        assert panel.folder_matches.count() == 1 and not panel.groups and not panel.link_groups
        assert not panel.select_extra.isEnabled()
        panel.prune()
        assert panel.folder_matches.count() == 0
    finally:
        dialog.close()
        panel.stop(wait=True)
        panel.close()


def test_metadata_groups_cannot_select_extras_or_choose_keepers(qapp, tmp_path):
    make_tree(tmp_path, {"a": {"Example.zip": b"x"}, "b": {"Example.zip": b"z", "example (2).zip": b"y"}})
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        for mode in METADATA_MODES:
            _search(panel, mode, qapp)
            assert panel.model.rowCount() == 1
            if mode == "similar_name":
                assert panel.model.rowCount(panel.model.index(0, 0)) == 3
            panel.view.setCurrentIndex(panel.model.index(0, 0, panel.model.index(0, 0)))
            assert panel.compare.isEnabled()
            assert not any(button.isEnabled() for button in (panel.link_extra, panel.keep_selected, panel.select_extra))
            assert not panel.groups and not panel.link_groups
    finally:
        panel.stop(wait=True)
        panel.close()


def test_quality_suggestion_only_moves_comparison_and_zoom_preserves_choice(qapp, tmp_path):
    for name, size in (("small.png", 32), ("large.jpg", 128)):
        Image.new("RGB", (size, size), "yellow").save(tmp_path / name)
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        _search(panel, "photos", qapp)
        assert panel.model.rowCount() == 1
        index = panel.model.index(0, 0, panel.model.index(0, 0))
        dialog = CopyComparison(index, "B", panel, exact=False, quality=panel._photos.quality)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        qapp.processEvents()
        dialog.strategy.setCurrentIndex(dialog.strategy.findData("resolution"))
        dialog.suggest.click()
        assert "large.jpg" in dialog.left.description.toPlainText()
        assert "128×128" in dialog.left.description.toPlainText()
        width = dialog.left.image.pixmap().width()
        dialog.zoom.setValue(200)
        assert dialog.left.image.pixmap().width() == 2 * width
        assert not dialog.choice.isValid() and dialog.left.keep.isHidden()
        dialog.reject()
        dialog.shutdown()
    finally:
        panel.stop(wait=True)
        panel.close()


def test_suggestions_require_evidence(tmp_path):
    make_tree(tmp_path, {"one": {"a": b"a"}, "two": {"b": b"b"}})
    os.utime(tmp_path / "one/a", (1_600_000_000, 1_600_000_000))
    files = sorted(scan(tmp_path).root.iter_files(), key=lambda node: node.name)
    assert recommend(files, "oldest", "", {}) is files[0]
    assert recommend(files, "newest", "", {}) is files[1]
    assert recommend(files, "folder", str(tmp_path / "two"), {}) is files[1]
    assert recommend(files, "drive", str(tmp_path.anchor), {}) is None, "both on that drive: a tie picks none"
    assert recommend(files, "resolution", "", {}) is None
    assert recommend(files, "metadata", "", {files[1]: MediaQuality(tags=3)}) is files[1]


def test_keyframe_previews_cancellation_and_nonexact_video_candidates(tmp_path):
    program = duplicate_video._program(os.environ.get("PATH", ""))
    if program is None:
        pytest.skip("Optional FFmpeg unavailable")
    for number, codec in enumerate(("mpeg4", "mjpeg")):
        command = [program, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x96:rate=3:duration=1",
                   "-threads", "1", "-c:v", codec, "-g", "1", "-f", "avi", "pipe:1"]
        result = subprocess.run(command, check=True, capture_output=True, timeout=15,  # noqa: S603
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        (tmp_path / f"{number}.avi").write_bytes(result.stdout)
    root = scan(tmp_path).root
    cancel = threading.Event()
    result = similar_frames(root, 1, 8, cancel, _progress)
    assert result.files_read == 2 and len(result.groups) == 1
    first = root.children[0]
    start = duplicate_video.frame_at(first, cancel, 0)
    later = duplicate_video.frame_at(first, cancel, 600)
    assert start and later and start.tobytes() != later.tobytes()
    assert duplicate_video.frame_at(first, cancel, 2000) is None
    assert later.tobytes() == duplicate_video.keyframes(first, cancel)[2].tobytes()
    image = duplicate_video.video_thumbnail(first, cancel)
    assert image and image.startswith(b"\x89PNG")
    (tmp_path / first.name).write_bytes(b"changed")
    assert duplicate_video.video_thumbnail(first, cancel) is None
    assert duplicate_video.frame_at(first, cancel, 0) is None
    cancel.set()
    with pytest.raises(ArchiveCancelledError):
        duplicate_video.frame_at(first, cancel, 0)
    with pytest.raises(ArchiveCancelledError):
        duplicate_video.video_thumbnail(first, cancel)


def test_prune_removes_one_sided_exact_match(qapp, tmp_path):
    make_tree(tmp_path, {"a": {"file": b"ab", "extra": b"ab"}, "b": {"file": b"ab"}})
    root = scan(tmp_path).root
    panel = DuplicatesPanel()
    panel.set_root(root)
    panel.scope = ComparisonScope("two_folders", str(tmp_path / "a"), str(tmp_path / "b"))
    try:
        panel._found = panel.scope.filter(find_duplicates(root, min_size=1))
        panel._groups = panel._found.groups
        assert len(panel.groups) == 1
        next(node for node in root.children if node.name == "b").parent = None
        panel.prune()
        assert not panel.groups and not panel.select_extra.isEnabled()
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


def test_three_photo_previews_scroll_together_and_fit(qapp, tmp_path):
    for n in range(3):
        Image.new("RGB", (500 + n * 20, 300), "yellow").save(tmp_path / f"{n}.png")
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        _search(panel, "photos", qapp)
        index = panel.model.index(0, 0, panel.model.index(0, 0))
        dialog = CopyComparison(index, "B", panel, exact=False, quality=panel._photos.quality)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.resize(1150, 720)
        dialog.show()
        assert not dialog.three.isHidden()
        dialog.three.click()
        dialog.zoom.setValue(400)
        for member in dialog.members:
            member.preview.enabled.setChecked(True)
        _wait(qapp, lambda: all(not m.preview.picture.pixmap().isNull() for m in dialog.members))
        qapp.processEvents()
        for member in dialog.members:
            assert member.width() < dialog.width() / 2
            assert member.image.isHidden()
        bars = [m.preview.viewport.horizontalScrollBar() for m in dialog.members]
        assert all(bar.maximum() > 0 for bar in bars)
        bars[1].setSliderPosition(bars[1].maximum() // 2)
        assert all(abs(bar.value() / bar.maximum() - 0.5) < 0.01 for bar in bars)
        dialog.zoom.setValue(300)
        qapp.processEvents()
        assert all(abs(bar.value() / bar.maximum() - 0.5) < 0.01 for bar in bars)
        dialog.middle.preview.enabled.setChecked(False)
        assert dialog.middle.preview.viewport.isHidden()
        assert dialog.middle.preview.original.isNull()
        dialog.reject()
        dialog.shutdown()
    finally:
        panel.stop(wait=True)
        panel.close()


def test_preferred_source_format_uses_decoded_content_only(qapp, tmp_path):
    for name, fmt, size in (("source.jpg", "PNG", 80), ("copy.png", "JPEG", 200), ("thumb.png", "PNG", 32)):
        Image.new("RGB", (size, size), "yellow").save(tmp_path / name, format=fmt)
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        _search(panel, "photos", qapp)
        files = panel._photos.groups[0].files
        quality = panel._photos.quality
        assert recommend(files, "format:PNG", "", quality).name == "source.jpg"
        assert recommend(files, "format:TIFF", "", quality) is None
        assert recommend(files, "format:", "", {}) is None
        quality[Node("unrelated.tiff", False)] = MediaQuality(image_format="TIFF")
        index = panel.model.index(0, 0, panel.model.index(0, 0))
        dialog = CopyComparison(index, "B", panel, exact=False, quality=quality)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        assert dialog.strategy.findData("format:TIFF") == -1
        for fmt, name in (("JPEG", "copy.png"), ("PNG", "source.jpg")):
            dialog.strategy.setCurrentIndex(dialog.strategy.findData("format:" + fmt))
            dialog.suggest.click()
            assert name in dialog.left.description.toPlainText()
            assert fmt in dialog.left.description.toPlainText()
            assert not dialog.choice.isValid() and dialog.left.keep.isHidden()
        dialog.reject()
        dialog.shutdown()
    finally:
        panel.stop(wait=True)
        panel.close()


@pytest.fixture
def video_dialog(qapp, tmp_path, monkeypatch):
    make_tree(tmp_path, {"one.avi": b"a", "two.avi": b"b", "three.avi": b"c"})
    root = scan(tmp_path).root
    files = list(root.iter_files())
    panel = DuplicatesPanel()
    panel.model.set_groups([("clips", files)], "auto")
    index = panel.model.index(0, 0, panel.model.index(0, 0))
    quality = {node: MediaQuality(video_seconds=2 if node is files[0] else 4) for node in files}
    started = threading.Event()

    def sample(_node, stop, at_ms):
        if at_ms == 0:
            started.set()
            stop.wait(3)
            return Image.new("RGB", (4, 4), "red")
        return Image.new("RGB", (4, 4), "blue")

    monkeypatch.setattr(video_timeline, "frame_at", sample)
    monkeypatch.setattr(video_timeline, "keyframes", lambda *_args: (Image.new("RGB", (4, 4), "green"),))
    dialog = CopyComparison(index, "auto", panel, exact=False, quality=quality)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    try:
        yield dialog, panel, started
    finally:
        dialog.reject()
        dialog.shutdown()
        panel.stop(wait=True)
        panel.close()


def test_video_timeline_discards_stale_frames(qapp, video_dialog):
    dialog, _, started = video_dialog
    timeline = dialog.timeline
    assert not started.is_set()
    timeline.mode.setCurrentIndex(1)
    _wait(qapp, started.is_set)
    timeline.seconds.setValue(1)
    assert dialog.left.frame.pixmap().isNull()
    dialog.three.click()
    _wait(qapp, lambda: all(not m.frame.pixmap().isNull() for m in dialog.members))
    assert dialog.left.frame.pixmap().toImage().pixelColor(0, 0).blue() == 255
    timeline.slider.setValue(3000)
    assert dialog.left.frame.pixmap().isNull()
    _wait(qapp, lambda: not dialog.right.frame.pixmap().isNull())
    assert dialog.left.frame.text() == video_timeline.tr("dupe_ended")
    timeline.mode.setCurrentIndex(2)
    _wait(qapp, lambda: not dialog.left.frame.pixmap().isNull())
    timeline.mode.setCurrentIndex(3)
    _wait(qapp, lambda: dialog.left.frame.text() == video_timeline.tr("dupe_no_frame"))
    assert dialog.left.frame.pixmap().isNull() and not dialog.choice.isValid()
    timeline.mode.setCurrentIndex(0)
    assert dialog.left.frame.isHidden() and not dialog.left.preview.isHidden()


def test_video_timeline_closes_during_decode_on_reset(qapp, video_dialog):
    dialog, panel, started = video_dialog
    timeline = dialog.timeline
    timeline.mode.setCurrentIndex(1)
    _wait(qapp, started.is_set)
    panel.model.set_groups([], "auto")
    _wait(qapp, lambda: not dialog.isVisible() and timeline.worker is None)
    assert not timeline.timer.isActive() and not dialog.choice.isValid()
    assert all(m.frame.pixmap().isNull() for m in dialog.members)


def test_timeline_reaches_late_frame_without_expanding_keyframe_search(tmp_path, monkeypatch):
    program = duplicate_video._program(os.environ.get("PATH", ""))
    if program is None:
        pytest.skip("Optional FFmpeg unavailable")
    target = tmp_path / "long clip.avi"
    source = ("color=c=red:size=640x360:rate=10:duration=3[a];"
              "color=c=blue:size=640x360:rate=10:duration=1[b];[a][b]concat=n=2:v=1:a=0")
    command = [program, "-v", "error", "-f", "lavfi", "-i", source, "-r", "10", "-threads", "1",
               "-c:v", "rawvideo", "-pix_fmt", "yuv420p", str(target)]
    subprocess.run(command, check=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603
    node, = scan(tmp_path).root.iter_files()
    assert node.size > 12 << 20
    cancel = threading.Event()
    calls = []
    launch = subprocess.Popen

    def observe(args, **kwargs):
        assert str(target) not in args
        calls.append((args, kwargs["stdin"]))
        return launch(args, **kwargs)

    monkeypatch.setattr(duplicate_video.subprocess, "Popen", observe)
    late = duplicate_video.frame_at(node, cancel, 3700)
    assert late and late.getpixel((56, 56))[2] > 200
    assert calls[0][1] != subprocess.PIPE and calls[0][1].closed
    assert "fd:" in calls[0][0]
    assert duplicate_video.keyframes(node, cancel)[0].getpixel((56, 56))[0] > 200
    assert calls[-1][1] == subprocess.PIPE
    assert duplicate_video.frame_at(node, cancel, 5000) is None
    run = duplicate_video._run
    deadlines = []

    def no_seek(program, stream, stop, **kwargs):
        deadlines.append(kwargs["deadline"])
        if kwargs.get("seek"):
            stream.read(123)
            raise duplicate_video._SeekError
        assert os.lseek(stream.fileno(), 0, os.SEEK_CUR) == 0
        return run(program, stream, stop, **kwargs)

    monkeypatch.setattr(duplicate_video, "_run", no_seek)
    fallback = duplicate_video.frame_at(node, cancel, 3700)
    assert fallback and fallback.tobytes() == late.tobytes()
    assert len(deadlines) == 2 and deadlines[0] == deadlines[1]


def test_timeline_long_duration_does_not_overflow_slider(video_dialog):
    dialog, _, _ = video_dialog
    dialog.quality = {n: MediaQuality(video_seconds=30 * 86400) for n in dialog.quality}
    timeline = video_timeline.VideoTimeline(dialog)
    timeline.seconds.setValue(2_500_000.001)
    assert timeline.offset_ms() == 2_500_000_001
    timeline.slider.setValue(timeline.slider.maximum())
    assert timeline.seconds.value() == 30 * 86400


def test_seek_rechecks_file_after_decoder_returns(tmp_path, monkeypatch):
    path = tmp_path / "changed.avi"
    path.write_bytes(b"recorded")
    node, = scan(tmp_path).root.iter_files()
    calls = []

    def change(_program, stream, _cancel, **_kwargs):
        calls.append(stream)
        os.utime(path, (1_600_000_000, 1_600_000_000))
        return bytes(duplicate_video._FRAME_BYTES)

    monkeypatch.setattr(duplicate_video, "_program", lambda _path: "decoder")
    monkeypatch.setattr(duplicate_video, "_run", change)
    assert duplicate_video.frame_at(node, threading.Event(), 100) is None
    assert len(calls) == 1 and calls[0].closed
    assert duplicate_video.frame_at(node, threading.Event(), 100) is None
    assert len(calls) == 1


def test_comparison_steps_through_groups_queues_and_keeps_from_the_keyboard(qapp, tmp_path, monkeypatch):
    from je_file_tree.gui.tree_model import NODE_ROLE

    make_tree(tmp_path, {"a": {"one.bin": b"A" * 64, "two.bin": b"A" * 64},
                         "b": {"one.bin": b"B" * 64, "two.bin": b"B" * 64}})
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    queued, seen = [], []
    panel.queue_requested.connect(queued.extend)

    def drive(dialog):
        seen.append((dialog.group.row(), dialog.previous_group.isEnabled(), dialog.next_group.isEnabled()))
        if len(seen) == 1:
            dialog._queue_right()
            dialog._queue_right()
            assert len(dialog.queued) == 1, "the same copy is queued once"
            dialog._go(1)
        else:
            dialog._go(1)  # past the last group: ignored
            dialog._keep_right()
        return dialog.result()

    monkeypatch.setattr(CopyComparison, "exec", drive)
    try:
        _search(panel, "exact", qapp)
        assert panel.model.rowCount() == 2
        first = panel.model.index(0, 0, panel.model.index(0, 0))
        panel.view.setCurrentIndex(first)
        panel.compare_copies()
        assert seen == [(0, False, True), (1, True, False)]
        assert len(queued) == 1 and queued[0] in panel.groups[0].files
        kept = panel.groups[1].kept
        assert kept is not None and kept in panel.groups[1].files
        assert panel.view.currentIndex().parent().row() == 1
        assert panel.view.currentIndex().data(NODE_ROLE) is kept
    finally:
        panel.stop(wait=True)
        panel.close()
