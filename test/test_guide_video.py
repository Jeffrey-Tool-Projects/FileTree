"""The two feature videos: a complete storyboard, chapter times the website links to, and made-up answers only."""

import os
from pathlib import Path
import struct

import pytest

from je_file_tree import duplicate_video
from je_file_tree.core import media_distribution as media_core
from je_file_tree.gui import (
    autostart, bin_labels, history, media_distribution, media_preview, preview_pane, programs, remote_scan,
    scan_overview, trash_view, volumes, window_dialogs,
)
from tools import guide_demo, guide_text, make_guide_video
from tools.guide_film import SECONDS
from tools.guide_scenes import Guide

NOW = 1_790_000_000.0
VIDEOS = Path(__file__).resolve().parents[1] / "Description" / "Video"
STARTS = [0, 36, 84, 120, 150, 216, 252, 294]  # seconds; the website and the introduction page link to them


def test_the_storyboard_has_a_caption_and_a_method_for_every_scene() -> None:
    assert len(guide_text.SCENES) == len(set(guide_text.SCENES)) == 55  # noqa: PLR2004 - 5:30 at six seconds each
    assert all(callable(getattr(Guide, name)) for name in guide_text.SCENES)
    assert all(headline.strip() and line.strip() for headline, line in guide_text.CAPTIONS.values())
    order = [guide_text.SCENES.index(name) for name in guide_text.OVERVIEW]
    assert len(order) == 16 and order == sorted(order)  # noqa: PLR2004 - 1:36
    assert all(any(name in scenes for name in guide_text.OVERVIEW) for _title, scenes in guide_text.CHAPTERS), \
        "each chapter's process films a part of the short version too"


def test_chapters_start_where_the_website_links_to() -> None:
    marks = make_guide_video.chapter_marks("full").splitlines()
    assert [int(line.partition("=")[2]) for line in marks if line.startswith("START=")] == STARTS
    assert marks[-1].startswith("title=") and marks[-2] == "END=330"
    assert "[CHAPTER]" not in make_guide_video.chapter_marks("overview")


@pytest.mark.parametrize(("version", "count"), [("full", 55), ("overview", 16)])
def test_published_video_and_subtitles_belong_together(version: str, count: int) -> None:
    name = make_guide_video.NAMES[version]
    written = (VIDEOS / f"{name}.srt").read_text(encoding="utf-8-sig")
    assert written == make_guide_video.subtitles(version), "the storyboard changed: film the videos again"
    assert written.count(" --> ") == count
    movie = (VIDEOS / f"{name}.mp4").read_bytes()
    header = movie.index(b"mvhd") + 16  # after the version and two dates: ticks per second, then the length
    scale, length = struct.unpack(">II", movie[header:header + 8])
    assert abs(length / scale - count * SECONDS) < 1
    assert b"soun" in movie[:movie.index(b"mdat")], "the music is kept"


def test_every_question_to_this_computer_can_still_be_replaced() -> None:
    """The stage sets these names; after a rename the filming would read the real computer instead."""
    for owner, names in {
        programs: ("installed_programs", "measure_folder"), preview_pane: ("read_preview",),
        media_distribution: ("refresh_video_probe", "reader_count", "media_distribution"),
        media_preview: ("read_preview",), media_core: ("_group",), duplicate_video: ("video_thumbnail",),
        volumes.VolumesWorker: ("run",), trash_view: ("list_trash",), bin_labels: ("trash_usage",),
        window_dialogs: ("DisksDialog",), autostart: ("registration", "Registration"),
        remote_scan.RemoteScanWorker: ("run",), history.HistoryWorker: ("run",), scan_overview: ("import_scan",),
    }.items():
        assert all(hasattr(owner, name) for name in names), owner


def test_made_up_folders_add_up_and_name_nobody() -> None:
    made = guide_demo.build(NOW)
    files = [node for node in made.root.iter_nodes() if not node.is_dir]
    assert made.root.size == sum(node.size for node in files) and made.root.file_count == len(files)
    assert all(node.path.startswith("C:\\Users\\demo" + os.sep) for node in files)
    assert guide_demo.saved_scan(made, NOW).size < made.root.size
    trend = guide_demo.history(NOW, made.root)
    assert trend.points[-1].size == made.root.size, "the last recorded scan is the one on screen"
    assert {label for label, _scan in guide_demo.computers(NOW)} == {"Laptop", "Office PC", "Media PC"}
