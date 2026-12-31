"""The introduction video: complete captions, made-up data that adds up, and files the documents link to."""

import os
from pathlib import Path
import struct

from PySide6.QtGui import QColor, QImage
import pytest

from je_file_tree.gui import main_window
from je_file_tree.gui.chart_palette import PALETTES, STANDARD
from je_file_tree.gui.i18n import LANGUAGES
from je_file_tree.gui.strings import STRINGS
from tools import intro_demo, make_intro_media
from tools.intro_text import CHAPTERS, TEXTS

NOW = 1_790_000_000.0
MEDIA = Path(__file__).resolve().parents[1] / "Description" / "Promo" / "Intro"
PICTURES = MEDIA.parents[1] / "Intro" / "images"


def test_every_language_has_every_caption() -> None:
    assert set(TEXTS) == set(LANGUAGES)
    for texts in TEXTS.values():
        assert set(texts) == {"title", *CHAPTERS, "end"}
        assert all(headline.strip() and line.strip() for headline, line in texts.values())


@pytest.mark.parametrize("language", LANGUAGES)
def test_introduction_matches_the_welcome_and_about_text(language: str) -> None:
    description = TEXTS[language]["title"][1]
    messages = STRINGS[language]
    assert messages["welcome_title"] == description
    assert f"<p>{description}</p>" in messages["about_text"]
    assert messages["welcome_subtitle"] and "{version}" in messages["about_text"]


def test_storyboard_films_each_chapter_and_the_preview_uses_them() -> None:
    assert all(callable(getattr(make_intro_media.Shoot, name)) for name in CHAPTERS)
    assert len(make_intro_media.MARKS) == len(CHAPTERS)
    assert set(make_intro_media.MARKS) <= set(PALETTES[STANDARD])
    assert {name for name, _start, _length in make_intro_media.PREVIEW} <= set(CHAPTERS)


def test_filming_can_still_switch_off_both_removal_workers() -> None:
    """The stage replaces these two names; a rename must not leave the filming with real workers."""
    assert hasattr(main_window, "TrashWorker") and hasattr(main_window, "PermanentDeleteWorker")


def test_made_up_folder_adds_up_and_names_nobody() -> None:
    made = intro_demo.build(NOW)
    files = [node for node in made.root.iter_nodes() if not node.is_dir]
    assert made.root.path == ("C:\\Users\\demo" if os.name == "nt" else "/home/demo")
    assert os.path.isabs(made.root.path)
    assert made.root.size == sum(node.size for node in files)
    assert made.root.file_count == len(files)
    assert made.root.size < intro_demo.DISK_TOTAL - intro_demo.DISK_FREE
    assert all(node.path.startswith(made.root.path + os.sep) for node in files)
    for group in made.duplicates().groups:
        assert {node.size for node in group.files} == {group.size}


def test_running_scan_ends_at_the_finished_folder() -> None:
    made = intro_demo.build(NOW)
    sizes = []
    for root, progress in intro_demo.growing(made.root):
        assert progress.size == root.size
        sizes.append(root.size)
    assert sizes == sorted(sizes)
    assert (root.size, root.file_count) == (made.root.size, made.root.file_count)
    assert progress.folders == made.root.dir_count


def test_picture_keeps_rare_colours_and_clear_corners(tmp_path: Path) -> None:
    pytest.importorskip("numpy", reason="only the filming needs numpy")
    from tools.intro_picture import save_picture  # noqa: PLC0415 - it imports numpy
    image = QImage(1920, 60, QImage.Format.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            image.setPixelColor(x, y, QColor(x * 255 // 1920, x * 255 // 1920, 120 + y))
    marks = {(300 * number + 100, 30): QColor(name) for number, name in enumerate(("#2da44e", "#d1242f", "#8250df"))}
    for (x, y), colour in marks.items():
        image.setPixelColor(x, y, colour)
    image.setPixelColor(0, 0, QColor(0, 0, 0, 0))
    save_picture(image, tmp_path / "picture.png")
    saved = QImage(str(tmp_path / "picture.png"))
    assert saved.pixelColor(0, 0).alpha() == 0
    assert all(saved.pixelColor(x, y).name() == colour.name() for (x, y), colour in marks.items())


@pytest.mark.parametrize("language", LANGUAGES)
def test_video_runs_as_long_as_its_description_says(language: str) -> None:
    film = MEDIA / f"FileTree_intro_{language}.mp4"
    if not film.is_file():
        pytest.skip("the videos are not in Git; tools/make_intro_media.py makes this one")
    movie = film.read_bytes()
    header = movie.index(b"mvhd") + 16  # after the version and two dates: ticks per second, then the length
    scale, length = struct.unpack(">II", movie[header:header + 8])
    assert round(length / scale) == 73  # noqa: PLR2004 - what the offline library says


@pytest.mark.parametrize("language", LANGUAGES)
def test_published_media_is_complete(language: str) -> None:
    assert (MEDIA / f"preview_{language}.webp").read_bytes()[8:12] == b"WEBP"
    english = [path.name for path in sorted((PICTURES / "en").glob("*.png"))]
    assert len(english) == 12  # noqa: PLR2004 - the pages the video visits
    assert [path.name for path in sorted((PICTURES / language).glob("*.png"))] == english
