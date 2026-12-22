"""Guard the boundary between preview-only matches and actual duplicate proofs."""

from __future__ import annotations

import math
import os
import stat
import struct
import subprocess
import threading
from types import SimpleNamespace
import wave

from PIL import Image, ImageDraw
import pytest

from conftest import make_tree
from test_duplicate_expansion import _search

from je_file_tree import duplicate_video
from je_file_tree.core.duplicate_folders import find_duplicate_folders
from je_file_tree.core.duplicates import DuplicateGroup, DuplicateResult
from je_file_tree.core.duplicates_compare import ComparisonScope, drive_totals, recommend, recommend_chain
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.similar_photos import MediaQuality, PhotoSearchCancelledError
from je_file_tree.core.snapshot import pack_snapshot
from je_file_tree.duplicate_audio import fingerprint
from je_file_tree.gui import scan_worker
from je_file_tree.gui.duplicates_panel import DuplicatesPanel


@pytest.fixture
def panel(qapp):
    widget = DuplicatesPanel()
    yield widget
    widget.stop(wait=True)
    widget.deleteLater()


def assert_review_only(panel):
    assert not panel.groups and not panel.link_groups and panel.extra_bytes is None
    assert not panel.keep_selected.isEnabled() and not panel.select_extra.isEnabled()
    assert not panel.link_extra.isEnabled()


def test_layout_ignores_bytes_but_not_names_structure_or_errors(tmp_path, panel, qapp):
    make_tree(tmp_path, {"a": {"f": {"x": b"x"}}, "b": {"f": {"x": b"more"}},
                         "c": {"f": {"y": b"x"}}})
    root = scan(tmp_path).root
    panel.set_root(root)
    _search(panel, "layout", qapp)
    assert panel.folder_matches.count() == 1
    assert {n.name for n in panel._found.folders[0].folders} == {"a", "b"}
    assert_review_only(panel)
    next(n for n in root.iter_files() if n.size > 1).error = "unreadable"
    assert not find_duplicate_folders(root, [], layout_only=True)
    panel.prune()
    assert panel.folder_matches.count() == 0


def test_renamed_suffix_keeps_proofs_until_the_last_different_suffix_leaves(tmp_path, panel, qapp):
    make_tree(tmp_path, {"a.txt": b"a", "b.TXT": b"a", "c": b"a", "d.png": b"d", "e.PNG": b"d"})
    panel.set_root(scan(tmp_path).root)
    _search(panel, "other_suffix", qapp)
    group, = panel.groups
    assert group.digest and set(group.proofs) == set(group.files)
    assert {n.name for n in group.files} == {"a.txt", "b.TXT", "c"}
    next(n for n in group.files if n.name == "c").detach()
    panel.prune()
    assert not panel.groups


def test_recompressed_rotated_centre_crop_is_only_a_candidate(tmp_path, panel, qapp):
    image = Image.new("RGB", (320, 240), "white")
    draw = ImageDraw.Draw(image)
    draw.polygon([(38, 54), (155, 40), (250, 120), (93, 180)], fill="gray")
    draw.ellipse((120, 120, 240, 190), fill="navy")
    draw.rectangle((40, 30, 90, 128), fill="black")
    image.save(tmp_path / "source.png")
    cropped = image.crop((32, 24, 288, 216)).transpose(Image.Transpose.ROTATE_90)
    cropped.resize((96, 128)).save(tmp_path / "variant.jpg", quality=90)
    panel.set_root(scan(tmp_path).root)
    _search(panel, "variants", qapp)
    assert panel.distance.maximum() == 6
    group, = panel._photos.groups
    assert len(group.files) == 2
    assert recommend(group.files, "detail", "", panel._photos.quality) in group.files
    assert recommend(group.files, "resolution", "", panel._photos.quality).name == "source.png"
    assert_review_only(panel)


def _tone(frequency):
    return b"".join(struct.pack("<h", round(12000 * math.sin(math.tau * frequency * i / 4000)))
                    for i in range(8000))


def test_audio_fingerprint_skips_silence_and_checks_cancel():
    stop = threading.Event()
    assert fingerprint(bytes(8000), stop) is None
    assert fingerprint(b"x", stop) is None
    low, high = (fingerprint(_tone(f), stop) for f in (440, 1190))
    assert (low ^ high).bit_count() > 16
    stop.set()
    with pytest.raises(PhotoSearchCancelledError):
        fingerprint(_tone(440), stop)


def test_ffmpeg_audio_compares_wav_and_flac_without_granting_proofs(tmp_path, panel, qapp):
    program = duplicate_video._program(os.environ.get("PATH", ""))
    if not program:
        pytest.skip("Optional FFmpeg unavailable")
    with wave.open(str(tmp_path / "sample.wav"), "wb") as target:
        target.setparams((1, 2, 4000, 0, "NONE", ""))
        target.writeframes(_tone(440) + _tone(790))
    command = [program, "-v", "error", "-i", "pipe:0", "-f", "flac", "pipe:1"]
    result = subprocess.run(command, input=(tmp_path / "sample.wav").read_bytes(),  # noqa: S603
                            check=True, capture_output=True, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    (tmp_path / "sample.flac").write_bytes(result.stdout)
    (tmp_path / "bad.mp3").write_bytes(b"broken")
    panel.set_root(scan(tmp_path).root)
    _search(panel, "audio", qapp)
    assert panel._photos.skipped == 1
    group, = panel._photos.groups
    assert {n.name for n in group.files} == {"sample.wav", "sample.flac"}
    assert_review_only(panel)


def _node(device, birth):
    info = SimpleNamespace(st_mode=stat.S_IFREG, st_dev=device, st_ino=birth, st_size=10, st_nlink=1,
                           st_mtime_ns=1, st_ctime_ns=1, st_atime=1, st_birthtime=birth, st_ctime=1)
    return Node("file", False, size=10, snapshot=pack_snapshot(info, file_times=True))


def test_cross_device_statistics_include_all_members_and_recommend_only_known_evidence():
    a, b, c = _node(1, 30), _node(1, 10), _node(2, 20)
    nodes = [a, b, c]
    assert ComparisonScope("different_drives").accepts(nodes)
    rows = drive_totals([DuplicateGroup(10, nodes)], threading.Event())
    assert [(r.groups, r.files, r.size) for r in rows] == [(1, 2, 20), (1, 1, 10)]
    assert recommend(nodes, "created", "", {}) is b
    assert recommend(nodes, "detail", "", {a: MediaQuality(detail=12), c: MediaQuality(detail=30)}) is c
    assert recommend([Node("missing", False)], "created", "", {}) is None
    assert recommend(nodes, "detail", "", {}) is None


def test_cross_drive_view_counts_matching_devices_and_clears_stale_rows(monkeypatch, panel, qapp, tmp_path):
    make_tree(tmp_path, {"a": b"abcdef", "b": b"abcdef", "c": b"abcdef"})
    root = scan(tmp_path).root
    nodes = list(root.iter_files())
    for index, node in enumerate(nodes):
        node.snapshot = _node(1 + index // 2, 100 + index).snapshot
    result = DuplicateResult([DuplicateGroup(6, nodes)], 3, 18, 0)
    monkeypatch.setattr(scan_worker, "find_duplicates", lambda *_args, **_kwargs: result)
    panel.set_root(root)
    panel.scope = ComparisonScope("different_drives")
    _search(panel, "exact", qapp)
    assert panel.folder_matches.count() == 2
    assert [r.size for r in panel._drives] == [12, 6]
    nodes[2].detach()
    panel.prune()
    assert not panel.groups and not panel.folder_matches.count()


def test_a_tie_or_a_lone_member_without_evidence_suggests_nothing():
    a, b = Node("a", False, modified=5.0), Node("b", False, modified=5.0)
    assert recommend([a, b], "newest", "", {}) is None, "equal candidates: FileTree does not pick one"
    assert recommend_chain([a, b], ["newest"], "", {}) is None
    lone = Node("lone", False)
    assert recommend([lone], "resolution", "", {}) is None, "no evidence, even for the only member"
    assert recommend_chain([lone], ["resolution", "metadata"], "", {}) is None
    assert recommend([lone], "resolution", "", {lone: MediaQuality(width=4, height=4)}) is lone
