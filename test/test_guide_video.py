"""The two feature videos: a complete storyboard, chapter times the website links to, and made-up answers only."""

import json
import os
from pathlib import Path
import re
import shlex
import struct

import pytest

from je_file_tree import cli, duplicate_video
from je_file_tree.core import content_search, media_distribution as media_core
from je_file_tree.core.compare import compare, compare_saved
from je_file_tree.core.dev_tools import ToolQuery, dev_tools
from je_file_tree.core.projects import ProjectInventory, ProjectQuery
from je_file_tree.gui import (
    autostart, bin_labels, history, media_distribution, media_preview, preview_pane, programs, remote_scan,
    scan_overview, trash_view, volumes, window_dialogs,
)
from tools import guide_demo, guide_stage, guide_text, make_guide_video, make_promo_index
from tools.guide_film import SECONDS
from tools.guide_scenes import EXAMPLES, MENU_TOURS, Guide
from tools.promo_media import kept_local

NOW = 1_790_000_000.0
VIDEOS = Path(__file__).resolve().parents[1] / "Description" / "Promo"
STARTS = [0, 72, 150, 210, 300, 390, 450, 516]  # seconds; the website and the introduction page link to them


def test_the_storyboard_has_a_caption_and_a_renderer_for_every_scene() -> None:
    assert len(guide_text.SCENES) == len(set(guide_text.SCENES)) == 100  # noqa: PLR2004 - 10:00 at six seconds each
    assert not (EXAMPLES.keys() & MENU_TOURS.keys())
    assert EXAMPLES.keys() | MENU_TOURS.keys() <= set(guide_text.SCENES)
    assert all(name in EXAMPLES or name in MENU_TOURS or callable(getattr(Guide, name, None))
               for name in guide_text.SCENES)
    assert all(headline.strip() and line.strip() for headline, line in guide_text.CAPTIONS.values())
    assert "compare" in guide_text.OVERVIEW
    assert all(label in guide_text.CAPTIONS["compare"][1] for label in ("增量上限", "上限檔案"))
    order = [guide_text.SCENES.index(name) for name in guide_text.OVERVIEW]
    assert len(order) == 16 and order == sorted(order)  # noqa: PLR2004 - 1:36
    assert all(any(name in scenes for name in guide_text.OVERVIEW) for _title, scenes in guide_text.CHAPTERS), \
        "each chapter's process films a part of the short version too"


def test_chapters_start_where_the_website_links_to() -> None:
    marks = make_guide_video.chapter_marks("full").splitlines()
    assert [int(line.partition("=")[2]) for line in marks if line.startswith("START=")] == STARTS
    assert marks[-1].startswith("title=") and marks[-2] == "END=600"
    page = (VIDEOS / "introduction_zh_TW.html").read_text(encoding="utf-8")
    links = re.findall(r'<a href="\./FileTree_Full_zh-TW\.mp4#t=(\d+)">([^<]+)</a>', page)
    assert [int(second) for second, _ in links] == STARTS
    assert "link.hash" in page and "movie.currentTime = start" in page
    assert "onclick=" not in page
    description = (VIDEOS / "FileTree_Intro_zh-TW.txt").read_text(encoding="utf-8-sig")
    for pos, (chapter, _), (_, caption) in zip(STARTS, guide_text.CHAPTERS, links, strict=True):
        mark = f"{pos // 60:02d}:{pos % 60:02d}　{chapter}"
        assert caption == mark and mark in description
    assert "[CHAPTER]" not in make_guide_video.chapter_marks("overview")


def test_guide_steps_have_a_direct_video_fallback_and_keep_the_chapter_list_separate() -> None:
    page = (VIDEOS / "introduction_zh_TW.html").read_text(encoding="utf-8")
    links = re.findall(r'<a class="watch-step" href="\./FileTree_Full_zh-TW\.mp4#t=(\d+)">([^<]+)</a>', page)
    scenes = ("text_search", "preview", "duplicates", "projects", "dev_tools", "problem_files", "reports")
    assert set(scenes) == set(make_promo_index.PRACTICE)
    for scene, (seconds, title) in zip(scenes, links, strict=True):
        start = guide_text.SCENES.index(scene) * guide_text.SECONDS
        assert int(seconds) == start and title.startswith(f"{start // 60:02d}:{start % 60:02d}")
    assert 'id="back-step"' in page and "originLink.focus(" in page and "movie.pause()" in page


def test_guide_keeps_a_direct_movie_and_illustrations_when_playback_is_blocked() -> None:
    page = (VIDEOS / "introduction_zh_TW.html").read_text(encoding="utf-8")
    assert 'aria-describedby="playback-note"' in page and 'id="playback-note" role="status"' in page
    assert 'href="#illustrations"' in page and 'id="illustrations"' in page
    assert 'class="save-movie" href="./FileTree_Full_zh-TW.mp4" target="_blank" rel="noopener"' in page
    assert "另開完整 MP4" in page and "下載完整 MP4" in page
    assert page.count('class="save-movie"') == 1
    assert 'class="guide-pdf" href="./FileTree_100_Steps_zh-TW.pdf" target="_blank" rel="noopener"' in page
    assert "NotAllowedError" in page and "aria-current" in page


@pytest.mark.parametrize(("version", "count"), [("full", 100), ("overview", 16)])
def test_video_and_subtitles_belong_together(version: str, count: int) -> None:
    name = make_guide_video.NAMES[version]
    written = (VIDEOS / f"{name}.srt").read_text(encoding="utf-8-sig")
    assert written == make_guide_video.subtitles(version), "the storyboard changed: film the videos again"
    assert written.count(" --> ") == count
    film = VIDEOS / f"{name}.mp4"
    if not film.is_file():
        pytest.skip("the videos are not in Git; tools/make_guide_video.py makes this one")
    movie = film.read_bytes()
    header = movie.index(b"mvhd") + 16  # after the version and two dates: ticks per second, then the length
    scale, length = struct.unpack(">II", movie[header:header + 8])
    assert abs(length / scale - count * SECONDS) < 1
    assert b"soun" in movie[:movie.index(b"mdat")], "the music is kept"


def test_local_tutorial_and_media_index_links_resolve() -> None:
    tutorial = (VIDEOS / "introduction_zh_TW.html").read_text(encoding="utf-8")
    index = (VIDEOS / "README.md").read_text(encoding="utf-8")
    links = re.findall(r'(?:src|href|poster)="([^"]+)"', tutorial) + re.findall(r"\]\(([^)]+)\)", index)
    for link in links:
        if not link.startswith(("https://", "#")):
            target = (VIDEOS / link.split("#")[0]).resolve()
            assert target.is_relative_to(VIDEOS) and (target.is_file() or kept_local(target)), link


def test_every_question_to_this_computer_can_still_be_replaced() -> None:
    """The stage sets these names; after a rename the filming would read the real computer instead."""
    for owner, names in {
        programs: ("installed_programs", "measure_folder"), preview_pane: ("read_preview",),
        content_search: ("opened",),
        media_distribution: ("refresh_video_probe", "reader_count", "media_distribution"),
        media_preview: ("read_preview",), media_core: ("_group",), duplicate_video: ("video_thumbnail",),
        volumes.VolumesWorker: ("run",), trash_view: ("list_trash",), bin_labels: ("trash_usage",),
        window_dialogs: ("DisksDialog",), autostart: ("registration", "Registration"),
        remote_scan.RemoteScanWorker: ("run",), history.HistoryWorker: ("run",), scan_overview: ("import_scan",),
    }.items():
        assert all(hasattr(owner, name) for name in names), owner


def test_filmed_text_search_uses_the_same_cp950_examples_as_the_download(monkeypatch) -> None:
    nodes = [node for node in guide_demo.build(NOW).root.iter_nodes() if not node.is_dir]
    files = [node for node in nodes if node.name.lower().endswith(".txt")]
    assert sorted(node.name for node in files) == ["CMakeLists.txt", "notes.txt"]
    with pytest.raises(OSError):
        guide_stage._text_sample(next(node for node in nodes if node not in files))
    monkeypatch.setattr(content_search, "opened", guide_stage._text_sample)
    result = content_search.search_contents(files, "警告", encoding="cp950")
    assert result is not None and result.read == 2 and not result.unreadable
    assert [node.name for node in result.files] == ["notes.txt"]
    assert "CP950" in guide_text.CAPTIONS["text_search"][1]
    hit = guide_stage._read_preview(result.files[0], encoding="cp950")
    assert "警告" in hit.text.splitlines()[3] and hit.more
    assert "第 4 行" in guide_text.CAPTIONS["preview"][1]


def test_made_up_folders_add_up_and_name_nobody() -> None:
    made = guide_demo.build(NOW)
    files = [node for node in made.root.iter_nodes() if not node.is_dir]
    assert made.root.size == sum(node.size for node in files) and made.root.file_count == len(files)
    home = "C:\\Users\\demo" if os.name == "nt" else "/home/demo"
    assert made.root.path == home and os.path.isabs(home)
    assert all(node.path.startswith(home + os.sep) for node in files)
    assert guide_demo.saved_scan(made, NOW).size < made.root.size
    trend = guide_demo.history(NOW, made.root)
    assert trend.points[-1].size == made.root.size, "the last recorded scan is the one on screen"
    assert {label for label, _scan in guide_demo.computers(NOW)} == {"Laptop", "Office PC", "Media PC"}


def test_filmed_project_order_and_multiple_pip_locations_are_real_measurements() -> None:
    root = guide_demo.build(NOW).root
    report = ProjectInventory(root, location_limit=100, as_of=NOW).collect(query=ProjectQuery(order="generated"))
    assert report is not None
    first, parent, nested = report.rows[:3]
    assert first.node.name == "shop-site" and first.generated > parent.generated > 0
    assert [(item.node.name, item.reviewable) for item in first.locations] == [("node_modules", True), (".git", False)]
    assert first.locations[0].node.size == first.generated and first.locations[1].node.size == first.git
    assert parent.node.name == "weather-app" and parent.generated == nested.generated
    assert nested.node.name == "native" and not nested.included_in_totals
    eligible = ProjectInventory(root, location_limit=100, as_of=NOW).collect(
        query=ProjectQuery(order="reviewable", reviewable_only=True))
    assert eligible is not None and eligible.rows[0].node is first.node
    assert eligible.rows[0].locations == first.locations[:1]
    assert eligible.rows[0].reviewable.size == first.generated
    tools = dev_tools(root)
    assert tools is not None
    pip = next(use for use in tools if use.tool.key == "pip")
    assert {node.name for node in pip.nodes} == {"Cache", "pip"}
    assert pip.size == sum(node.size for node in pip.nodes)
    selected, = ToolQuery(tools=("pip",), min_store_size=500 << 20).select(tools)
    assert [node.name for node in selected.nodes] == ["Cache"]
    assert selected.size == pip.nodes[0].size and pip.nodes[1].size < 500 << 20


@pytest.mark.parametrize("depth", [None, 0, 1, 2])
def test_demo_snapshots_can_be_broken_down_without_double_counting(depth):
    made = guide_demo.build(NOW)
    earlier = guide_demo.saved_scan(made, NOW)
    changes = compare(made.root, earlier, max_depth=depth, breakdown=True)
    assert sum(row.change for row in changes) == made.root.size - earlier.size
    first, second, _ = (scan for _name, scan in guide_demo.computers(NOW))
    offline = compare_saved(first, second, max_depth=depth, breakdown=True)
    assert sum(row.change for row in offline) == second.size - first.size


def test_examples_in_the_video_and_html_match_the_cli() -> None:
    parser = cli._parser()
    page = (VIDEOS / "introduction_zh_TW.html").read_text(encoding="utf-8")
    examples = re.findall(r"<pre>(.*?)</pre>", page, re.DOTALL)
    assert examples[0] == "size:&gt;5GB ext:zip,7z"
    assert all("\n" not in example and example.startswith("je-file-tree") for example in examples[1:])
    assert any("--open-scans old.json today.json" in line for line in examples)
    assert "clipboard.writeText(example.textContent)" in page and "selectAllChildren(example)" in page
    commands = re.findall(r"je-file-tree-cli [^<\r\n]+", page)
    commands.extend(command for _label, command in EXAMPLES["cli_scan"])
    args = [parser.parse_args(shlex.split(command, posix=False)[1:]) for command in commands]
    assert {arg.command for arg in args} >= {"projects", "dev-tools", "scan", "compare"}
    assert any(arg.command == "compare" and arg.growth and arg.breakdown for arg in args)
    assert any(arg.command == "search" and arg.encoding == "cp950" and arg.ci_summary for arg in args)
    assert any(arg.command == "compare" and arg.shared_html and arg.growth_file == ["growth-limits.txt"]
               and arg.ci_summary for arg in args)
    assert any(arg.command == "projects" and arg.locations and arg.locations_csv for arg in args)
    assert any(arg.command == "projects" and arg.reviewable_only and arg.sort == "reviewable"
               and arg.locations_csv == "review.csv" for arg in args)
    assert any(arg.command == "dev-tools" and arg.min_store_size == 500 << 20 and arg.tool == ["pip"]
               and arg.path_contains == "AppData/Local" and arg.csv == "pip.csv" for arg in args)
    assert any(arg.command == "scan" and arg.ci_summary and arg.inventories and arg.language == "zh-TW"
               and arg.inventory_html == "inventory.html" for arg in args)
    assert "FileTree_Inventory_zh-TW.html" in page


def test_every_player_exercise_runs_read_only_with_the_documented_json(tmp_path, capsys) -> None:
    """Run exactly what is offered to copy, replacing only the Windows example root."""
    (tmp_path / "sample.log").write_bytes(b"build failed\nBUILD FAILED\n")
    (tmp_path / "notes.txt").write_bytes(guide_demo.SEARCH_FILES["notes.txt"])
    (tmp_path / "ignored.md").write_bytes(b"build failed\n")
    for name in ("a.zip", "b.zip"):
        (tmp_path / name).write_bytes(b"0" * (1 << 20))
    before = {p: p.stat().st_size for p in tmp_path.iterdir()}
    page = make_promo_index.render()
    guide = (VIDEOS / "introduction_zh_TW.html").read_text(encoding="utf-8")
    results = {}
    for scene, (title, arguments, _) in make_promo_index.PRACTICE.items():
        command = f"je-file-tree-cli {arguments}"
        assert page.count(f'<code tabindex="0">{command}</code>') == 1
        assert f"指令練習 · {title}" in page
        if scene in ("text_search", "preview", "duplicates", "problem_files"):
            assert f"<pre>{command}</pre>" in guide
        args = [arg.strip('"') for arg in shlex.split(command, posix=False)[1:]]
        args[1] = str(tmp_path)
        assert cli.main(args) == cli.OK
        streams = capsys.readouterr()
        docs = [json.loads(row) for row in streams.out.splitlines()]
        assert not streams.err and len(docs) == (2 if scene == "preview" else 1)
        assert "sample.log" not in streams.out and "BUILD FAILED" not in streams.out
        results[scene] = docs[-1]
        assert not docs[0]["partial"]
        if scene == "preview":
            result, = docs[-1]["matches"]
            assert result["line"] == 4 and result["path"] == str(tmp_path / "notes.txt")
            assert "警告" not in streams.out
        else:
            assert "notes.txt" not in streams.out
    assert {p: p.stat().st_size for p in tmp_path.iterdir()} == before
    assert results["text_search"]["count"] == results["text_search"]["contents"]["read"] == 1
    assert results["duplicates"]["groups"] == 1 and results["duplicates"]["copies"] == 2
    assert results["duplicates"]["extra_bytes"] == 1 << 20
    assert results["projects"]["totals"]["reviewable_bytes"] == 0
    assert results["dev_tools"]["totals"]["store_count"] == 0
    assert "count" in results["problem_files"]
    assert results["reports"]["inventories"].keys() >= {"dev_tools", "projects"}
