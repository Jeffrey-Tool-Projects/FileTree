"""The illustrated tutorial: one story in data, captions and both texts, and archives that hold the present files."""

import html
from pathlib import Path
import re
from threading import Event

import pytest

from je_file_tree.core import media_distribution as media_core
from je_file_tree.core.compare import folder_key
from tools import guide_demo, make_tutorial_pictures as tutorial, tutorial_demo as demo
from tools.intro_demo import GB

NOW = 1_797_934_000.0
PROMO = tutorial.FOLDER / "Promo"


def test_every_size_the_captions_name_is_in_the_made_up_folder() -> None:
    made = demo.build(NOW)
    sizes = {name: node.size / GB for name, node in made.nodes.items()}
    assert made.root.size == 142 * GB and demo.DISK_FREE == 46 * GB
    assert sizes["Downloads"] == 31 and sum(sizes[name] for name in demo.INSTALLERS) == 27  # noqa: PLR2004 - captions
    assert 27 - tutorial._NEEDED == 3 and 46 + tutorial._NEEDED == 70  # noqa: PLR2004 - "3 GB more", "needs 70 GB"
    files = sorted((node for node in made.root.iter_nodes() if not node.is_dir), key=lambda node: -node.size)
    assert {node.parent.name for node in files[:2]} == {"NightRaid"}, "the two largest files are data of the game"
    found = [node for node in files if node.size > 5 * GB and node.name.endswith((".zip", ".7z"))]
    assert {node.path for node in found} == {made.nodes[name].path for name in demo.INSTALLERS}
    assert {node.parent.name for node in demo.duplicates(made).groups[0].files} == {"Downloads", "Backup"}


def test_earlier_scans_lead_to_the_one_on_screen() -> None:
    made = demo.build(NOW)
    assert {name: found[-1] * GB for name, found in demo.GROWTH.items()} == {
        folder.name: folder.size for folder in made.root.children}
    before = demo.saved_scan(made, NOW)
    assert (before.size, made.root.size - before.size) == (115 * GB, 27 * GB)
    changed = [path for path, node in made.nodes.items()
               if node.is_dir and before.folders[folder_key(path)].size != node.size]
    assert changed == ["Downloads"]
    trend = demo.history(NOW, made.root)
    assert trend.points[-1].size == made.root.size and trend.points[demo.SAVED_WEEK].size == before.size
    assert [point.entry.saved[:10] for point in (trend.points[0], trend.points[-1])] == list(demo.period(NOW))


def test_made_up_answers_stay_on_the_made_up_drive() -> None:
    made = demo.build(NOW)
    assert all(node.path.startswith("D:\\Games") for node in made.root.iter_nodes())
    listed = demo.programs(made.root, NOW)
    assert listed.rows[0].node is made.nodes["NightRaid"] and len(listed.rows) > 1
    media = demo.media_result(made.root, media_core._group, Event())
    assert media is not None
    assert {part.size for disk in demo.disks().disks for part in disk.partitions} >= {demo.DISK_TOTAL}
    assert all(hasattr(demo, name) for name in (
        "build", "programs", "reported_size", "media_result", "forecasts", "trash_listing", "TRASH", "disks",
        "remote_result", "history", "saved_scan")), "the stage asks the module for these"
    assert set(demo.GROWTH) == {folder.name for folder in made.root.children}
    assert guide_demo.PROGRAMS


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_web_page_and_forum_text_say_the_same() -> None:
    page = (PROMO / "introduction_zh_TW.html").read_text(encoding="utf-8")
    forum = (PROMO / "introduction_zh_TW.txt").read_text(encoding="utf-8")
    web = _lines(html.unescape(re.sub(r"<[^>]+>", "", page[page.index("<h2>01"):])))
    assert web == _lines(re.sub(r"\[/?(?:size|b|div|url|hr)[^\]]*\]", "", forum[forum.index("[size=6][b]01"):]))
    figures = re.findall(r'src="images/([^"]+)" alt="([^"]+)"></a><figcaption>圖 (\d+)　([^<]+)<', page)
    assert [name for name, *_rest in figures] == list(tutorial.NAMES)
    assert all(alternative == caption for _name, alternative, _number, caption in figures)


def test_every_picture_has_a_method_and_a_file() -> None:
    assert all(callable(getattr(tutorial.Tutorial, name)) for name in tutorial.PICTURES)
    assert sorted(path.name for path in (PROMO / "images").glob("*.png")) == list(tutorial.NAMES)
    assert (tutorial.FOLDER / tutorial.MAIN_WINDOW).read_bytes() == (PROMO / "images" / tutorial.NAMES[0]).read_bytes()


@pytest.mark.parametrize("archive", [tutorial.FORUM, tutorial.BUNDLE])
def test_archives_hold_the_present_files(archive: str) -> None:
    assert tutorial.up_to_date(archive), "run: py -3 tools/make_tutorial_pictures.py --pack"


def test_an_archive_is_written_only_when_a_member_changed(tmp_path: Path) -> None:
    images = tmp_path / "Promo" / "images"
    images.mkdir(parents=True)
    (tmp_path / "Video").mkdir()
    for name in tutorial.BUNDLED:
        if name != tutorial.FORUM:
            (tmp_path / name).write_bytes(b"one\n")
    assert tutorial.pack(tmp_path) == [tutorial.FORUM, tutorial.BUNDLE]
    (tmp_path / "Bahamut_Update_zh_TW.txt").write_bytes(b"one\r\n")  # only the line end, as Git writes it on Windows
    assert tutorial.pack(tmp_path) == []
    (tmp_path / "Bahamut_Update_zh_TW.txt").write_bytes(b"two\n")
    assert tutorial.pack(tmp_path) == [tutorial.BUNDLE]
    (images / tutorial.NAMES[4]).write_bytes(b"new")
    assert tutorial.pack(tmp_path) == [tutorial.FORUM, tutorial.BUNDLE]
    assert not list(tmp_path.rglob("*.tmp"))
