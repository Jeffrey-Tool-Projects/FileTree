"""The illustrated tutorial: a consistent story across the guide, its screenshots and the picture archive."""

import json
import os
from pathlib import Path
import re
import shlex
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import pytest

from je_file_tree import cli
from je_file_tree.core import media_distribution as media_core
from je_file_tree.core.compare import folder_key
from je_file_tree.core.content_search import search_contents
from je_file_tree.core.preview import TEXT_BYTES, read_match_preview, read_preview
from je_file_tree.core.scanner import scan
from je_file_tree.core.scan_overview import import_scan
from tools import guide_demo, make_tutorial_pictures as tutorial, tutorial_demo as demo
from tools.intro_demo import GB

NOW = 1_797_934_000.0
PROMO = tutorial.FOLDER / "Promo"


def test_every_size_the_captions_name_is_in_the_made_up_folder() -> None:
    made = demo.build(NOW)
    sizes = {name: node.size / GB for name, node in made.nodes.items()}
    assert made.root.size == 142 * GB and demo.DISK_FREE == 46 * GB
    assert sizes["Artifacts"] == 31 and sum(sizes[name] for name in demo.BUILDS) == 27  # noqa: PLR2004 - captions
    assert 27 - tutorial._NEEDED == 3 and 46 + tutorial._NEEDED == 70  # noqa: PLR2004 - "3 GB more", "needs 70 GB"
    files = sorted((node for node in made.root.iter_nodes() if not node.is_dir), key=lambda node: -node.size)
    assert {node.parent.name for node in files[:2]} == {"BuildLab"}, "the two largest files are development data"
    found = [node for node in files if node.size > 5 * GB and node.name.endswith((".zip", ".7z"))]
    assert {node.path for node in found} == {made.nodes[name].path for name in demo.BUILDS}
    assert {node.parent.name for node in demo.duplicates(made).groups[0].files} == {"Artifacts", "Backup"}


def test_earlier_scans_lead_to_the_one_on_screen() -> None:
    made = demo.build(NOW)
    assert {name: found[-1] * GB for name, found in demo.GROWTH.items()} == {
        folder.name: folder.size for folder in made.root.children}
    before = demo.saved_scan(made, NOW)
    assert (before.size, made.root.size - before.size) == (115 * GB, 27 * GB)
    changed = [path for path, node in made.nodes.items()
               if node.is_dir and before.folders[folder_key(path)].size != node.size]
    assert changed == ["Artifacts"]
    trend = demo.history(NOW, made.root)
    assert trend.points[-1].size == made.root.size and trend.points[demo.SAVED_WEEK].size == before.size
    assert [point.entry.saved[:10] for point in (trend.points[0], trend.points[-1])] == list(demo.period(NOW))


def test_made_up_answers_stay_on_the_made_up_drive() -> None:
    made = demo.build(NOW)
    assert all(node.path.startswith("D:\\Dev") for node in made.root.iter_nodes())
    listed = demo.programs(made.root, NOW)
    assert listed.rows[0].node is made.nodes["BuildLab"] and len(listed.rows) > 1
    media = demo.media_result(made.root, media_core._group, Event())
    assert media is not None
    assert {part.size for disk in demo.disks().disks for part in disk.partitions} >= {demo.DISK_TOTAL}
    assert all(hasattr(demo, name) for name in (
        "build", "programs", "reported_size", "media_result", "forecasts", "trash_listing", "TRASH", "disks",
        "remote_result", "history", "saved_scan")), "the stage asks the module for these"
    assert set(demo.GROWTH) == {folder.name for folder in made.root.children}
    assert guide_demo.PROGRAMS


def test_captures_and_downloads_use_the_same_dates(monkeypatch):
    stage = object.__new__(tutorial.TutorialStage)
    stage.now, stage.app = NOW, Mock()
    monkeypatch.setattr(tutorial.capacity, "_usage", None)
    monkeypatch.setattr(tutorial.GuideStage, "make_demo", lambda self: demo.build(self.now))
    made = tutorial.TutorialStage.make_demo(stage)
    stage.app.setCursorFlashTime.assert_called_once_with(0)
    before = demo.saved_scan(made, stage.now)
    today = demo.history(stage.now, made.root).points[-1].entry
    for filename, stamp in (("old.json", before.saved), ("today.json", today.saved)):
        saved = json.loads((PROMO / tutorial.SNAPSHOT_FOLDER / filename).read_text(encoding="utf-8"))
        assert saved["saved"] == stamp
    assert demo.period(stage.now)[-1] == today.saved[:10]


def test_failed_capture_does_not_leave_a_selection_in_the_next_picture():
    stage = SimpleNamespace(window=Mock(), demo=demo.build(NOW), wait=Mock())
    shot = SimpleNamespace(stage=stage, open=Mock())
    with pytest.raises(RuntimeError, match="retry"), tutorial.Tutorial._queue(shot):
        raise RuntimeError("retry")
    stage.window.review_queue.reset.assert_called_once_with()
    stage.window.statusBar.return_value.clearMessage.assert_called_once_with()


def test_tutorial_names_all_the_pictures_in_order() -> None:
    page = (PROMO / "introduction_zh_TW.html").read_text(encoding="utf-8")
    figures = re.findall(r'src="images/([^"]+)" alt="([^"]+)"></a><figcaption>圖 (\d+)　([^<]+)<', page)
    assert [name for name, *_rest in figures] == list(tutorial.NAMES)
    assert all(alternative == caption for _name, alternative, _number, caption in figures)


def test_every_picture_has_a_method_and_a_file() -> None:
    assert all(callable(getattr(tutorial.Tutorial, name)) for name in tutorial.PICTURES)
    assert sorted(path.name for path in (PROMO / "images").glob("*.png")) == list(tutorial.NAMES)
    assert (tutorial.FOLDER / tutorial.MAIN_WINDOW).read_bytes() == (PROMO / "images" / tutorial.NAMES[0]).read_bytes()


def test_picture_archive_holds_the_present_files() -> None:
    assert tutorial.up_to_date(), "run: py -3 tools/make_tutorial_pictures.py --pack"


def test_inventory_report_matches_the_recording_without_disclosing_workspace_names(tmp_path):
    report = tmp_path / "report.html"
    tutorial.inventory_example(report)
    html = report.read_text(encoding="utf-8")
    assert html == (tutorial.FOLDER / tutorial.INVENTORY_EXAMPLE).read_text(encoding="utf-8")
    assert "工程用量報表 · 示範資料" in html
    assert html.count('role="rowheader"') == 9 and "pip" in html and "Docker" in html
    assert "226,090,244,864 B" in html and "35,288,776,704 B" in html
    assert all(word not in html for word in ("shop-site", "AppData", "weather-app", "demo", "<script"))


def test_companion_report_reproduces_the_artifact_growth_with_no_double_counting(tmp_path):
    report = tmp_path / "report.html"
    tutorial.comparison_example(report)
    html = report.read_text(encoding="utf-8")
    assert html == (tutorial.FOLDER / tutorial.EXAMPLE).read_text(encoding="utf-8")
    assert "示範資料" in html and ">Artifacts</bdi>" in html
    assert f'+{27 * GB:,} B' in html and html.count('class="badge over"') == 2
    assert html.count('<th scope="row">') == 3
    tutorial.comparison_example(report, shared=True)
    shared = report.read_text(encoding="utf-8")
    assert shared == (tutorial.FOLDER / tutorial.SHARED_EXAMPLE).read_text(encoding="utf-8")
    assert "示範資料" in shared and "Artifacts" not in shared and "2026-12" not in shared
    assert shared.count(">資料夾 1</bdi>") == 2
    assert f'+{27 * GB:,} B' in shared and shared.count('class="badge over"') == 2
    assert shared.count('<th scope="row">') == 3


def test_an_archive_is_written_only_when_a_member_changed(tmp_path: Path) -> None:
    images = tmp_path / "Promo" / "images"
    images.mkdir(parents=True)
    for name in tutorial.NAMES:
        (images / name).write_bytes(b"one")
    assert tutorial.pack(tmp_path) == [tutorial.FORUM]
    assert tutorial.pack(tmp_path) == []
    (images / tutorial.NAMES[4]).write_bytes(b"new")
    assert tutorial.pack(tmp_path) == [tutorial.FORUM]
    assert not list(tmp_path.rglob("*.tmp"))


def test_filter_exercise_has_all_statuses_and_keeps_the_folder_change(tmp_path):
    example = tmp_path / "mixed.html"
    tutorial.comparison_example(example, limits=tutorial._FILTER_LIMITS)
    html = example.read_text("utf-8")
    assert html == (tutorial.FOLDER / tutorial.FILTER_EXAMPLE).read_text("utf-8")
    assert 'href="#changes"' in html and 'id="changes"' in html
    assert re.findall(r'<tr data-check="(\w+)">', html) == ["over", "over", "within", "unknown"]
    assert re.findall(r'<input type="radio" name="limits" id="show-(\w+)"', html) == [
        "all", "over", "unknown", "within"]
    assert ">BuildLab</bdi>" in html and ">scratch</bdi>" in html
    assert html.count(">Artifacts</bdi>") == 2 and "上限 4 項，超標 2 項，未知 1 項" in html
    for file in (PROMO / "README.md", PROMO / "introduction_zh_TW.html", tutorial.ROOT / "tools/build_check_zh-TW.md"):
        guide = file.read_text("utf-8")
        assert all(rule in guide for rule in tutorial._FILTER_LIMITS.splitlines())


def test_picture_archive_ignores_mtime_and_preserves_unrelated_temporary_files(tmp_path: Path):
    archives = []
    for stamp in (NOW, NOW + 100_000):
        root = tmp_path / str(stamp)
        images = root / "Promo" / "images"
        images.mkdir(parents=True)
        for name in tutorial.NAMES:
            picture = images / name
            picture.write_bytes(name.encode("ascii"))
            os.utime(picture, (stamp, stamp))
        output = root / tutorial.FORUM
        sibling = output.with_suffix(".tmp")
        sibling.write_bytes(b"unrelated")
        assert tutorial.pack(root) == [tutorial.FORUM]
        assert sibling.read_bytes() == b"unrelated"
        archives.append(output.read_bytes())
    assert archives[0] == archives[1]


def test_invalid_archive_can_be_rebuilt_after_all_sources_are_ready(tmp_path: Path):
    images = tmp_path / "Promo" / "images"
    images.mkdir(parents=True)
    target = tmp_path / tutorial.FORUM
    target.write_bytes(b"interrupted")
    assert not tutorial.up_to_date(tmp_path)
    for name in tutorial.NAMES[:-1]:
        (images / name).write_bytes(b"data")
    with pytest.raises(FileNotFoundError):
        tutorial.pack(tmp_path)
    assert target.read_bytes() == b"interrupted"
    assert set(target.parent.iterdir()) == {images, target}
    (images / tutorial.NAMES[-1]).write_bytes(b"final")
    assert tutorial.pack(tmp_path) == [tutorial.FORUM]
    assert tutorial.up_to_date(tmp_path)


def test_prepared_search_commands_in_page_and_zip_find_the_same_lines(tmp_path, monkeypatch):
    from je_file_tree.gui.startup_search import startup_search
    from je_file_tree.core.search import FILES, Query, matching_files

    page = (PROMO / "introduction_zh_TW.html").read_text(encoding="utf-8")
    commands = re.findall(r"<pre>(je-file-tree --open-search [^<]+)</pre>", page)
    folder = tmp_path / "Search"
    folder.mkdir()
    with zipfile.ZipFile(tutorial.FOLDER / tutorial.SNAPSHOTS) as archive:
        prefix = tutorial.SNAPSHOT_FOLDER + "/"
        guide = archive.read(prefix + "README_zh-TW.md").decode("utf-8")
        for name in guide_demo.SEARCH_FILES:
            (folder / name).write_bytes(archive.read(prefix + "Search/" + name))
    monkeypatch.chdir(tmp_path)
    expected = [("build-142.log", 2049), ("notes.txt", 4)]
    for command, (filename, line) in zip(commands, expected, strict=True):
        assert command in guide.splitlines()
        request = startup_search(shlex.split(command)[1:])
        assert request.folder == str(folder)
        query = Query(text=request.name, kind=FILES)
        candidates = list(matching_files(scan(folder).root, query, cancel=Event()))
        assert len(candidates) == 2
        found = search_contents(candidates, request.text, encoding=request.encoding, capture="lines")
        assert [node.name for node in found.files] == [filename]
        assert list(found.first_lines) == [line]


def test_direct_command_in_guide_opens_the_downloadable_pair_with_the_expected_limits(tmp_path, monkeypatch):
    from je_file_tree.gui import startup_changes
    page = (PROMO / "introduction_zh_TW.html").read_text(encoding="utf-8")
    (command,) = re.findall(r"<pre>(je-file-tree --open-changes [^<]+)</pre>", page)
    with zipfile.ZipFile(tutorial.FOLDER / tutorial.SNAPSHOTS) as archive:
        for name in ("README_zh-TW.md", "old.json", "today.json", "growth-limits.txt"):
            (tmp_path / name).write_bytes(archive.read(tutorial.SNAPSHOT_FOLDER + "/" + name))
    assert command in (tmp_path / "README_zh-TW.md").read_text(encoding="utf-8").splitlines()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(tmp_path))
    request = startup_changes.startup_changes(shlex.split(command)[1:])
    reader = startup_changes._PairReader(request)
    reader.run()
    assert [item.scan.size for item in reader.scans] == [115 * GB, 142 * GB]
    assert [(check.path, check.change, check.over_by > 0) for check in reader.limits.result.checks] == [
        ("", 27 * GB, True), ("Artifacts", 27 * GB, True),
    ]
    assert all(not check.over_by for check in reader.limits.result.reverse)


def test_downloadable_snapshots_match_the_tutorial_and_both_documented_outcomes(tmp_path, capsys, monkeypatch):
    target = tmp_path / "build.zip"
    tutorial.snapshot_examples(target, unpacked=tmp_path / tutorial.SNAPSHOT_FOLDER)
    assert target.read_bytes() == (tutorial.FOLDER / tutorial.SNAPSHOTS).read_bytes()
    names = ("README_zh-TW.md", "old.json", "today.json", "growth-limits.txt")
    with zipfile.ZipFile(target) as archive:
        samples = ("notes.txt", "CMakeLists.txt", "build-141.log", "build-142.log")
        members = [*names, *(f"Search/{name}" for name in samples)]
        assert archive.namelist() == [f"FileTree-Build-Check/{name}" for name in members]
        contents = {name: archive.read(f"FileTree-Build-Check/{name}") for name in names}
    for name, data in contents.items():
        (tmp_path / name).write_bytes(data)
        if name.endswith((".json", ".txt")):
            assert (tmp_path / tutorial.SNAPSHOT_FOLDER / name).read_bytes() == data
            assert (PROMO / tutorial.SNAPSHOT_FOLDER / name).read_bytes() == data
    limits = contents["growth-limits.txt"]
    assert limits == b"1GiB\nArtifacts=200MiB\n" and limits in contents[names[0]]
    before, after = (import_scan(tmp_path / name).scan for name in names[1:3])
    assert before.saved < after.saved and before.root == after.root == demo.HOME
    assert (before.size, after.size) == (115 * GB, 142 * GB)
    assert set(before.folders) == set(after.folders)
    assert not before.partial and not after.partial
    commands = re.findall(r"^je-file-tree-cli (compare .+)$", contents[names[0]].decode("utf-8"), re.MULTILINE)
    monkeypatch.chdir(tmp_path)
    for command, expected in zip(commands, (cli.OVER_BUDGET, cli.OK), strict=True):
        assert cli.main(shlex.split(command)) == expected
        result = capsys.readouterr()
        assert not result.err
        doc = json.loads(result.out)
        assert doc["net_change"] == 27 * GB
        assert doc["changes"] == [{"path": "Artifacts", "before": 4 * GB, "after": 31 * GB, "change": 27 * GB}]
        assert doc["growth_budget"]["over"] is (expected == cli.OVER_BUDGET)
        assert all(bool(rule["over_by"]) == doc["growth_budget"]["over"] for rule in doc["growth_budget"]["budgets"])
    assert all((tmp_path / name).read_bytes() == data for name, data in contents.items())
    assert ">Artifacts</bdi>" in (tmp_path / "changes.html").read_text("utf-8")
    shared = (tmp_path / "changes-shared.html").read_text("utf-8")
    assert "Artifacts" not in shared and shared.count(">資料夾 1</bdi>") == 2
    csv = (tmp_path / "changes.csv").read_text("utf-8-sig").splitlines()
    assert csv[1:] == [f"Artifacts,{4 * GB},{31 * GB},{27 * GB}"]


def test_downloaded_build_log_can_jump_beyond_the_regular_preview(tmp_path):
    page = (PROMO / "introduction_zh_TW.html").read_text(encoding="utf-8")
    folder = tutorial.SNAPSHOT_FOLDER + "/"
    with zipfile.ZipFile(tutorial.FOLDER / tutorial.SNAPSHOTS) as archive:
        guide = archive.read(folder + "README_zh-TW.md").decode("utf-8")
        data = archive.read(folder + "Search/build-142.log")
    for source in (guide, page):
        assert all(word in source for word in ("CACHE MISS", "2,049", "查看符合處", "回到開頭", "renderer.lib"))
    path = tmp_path / "build-142.log"
    path.write_bytes(data)
    (node,) = scan(tmp_path).root.children
    assert data.index(b"CACHE MISS") > TEXT_BYTES
    assert "CACHE MISS" not in read_preview(node, {}).text
    found = search_contents([node], "cache miss", capture="lines")
    assert found.count == 1 and list(found.first_lines) == [2049]
    hit = read_match_preview(node, "cache miss", found.first_lines[0], Event(), encoding="auto")
    assert hit.start_line == 2047 and hit.text.splitlines()[2:] == [
        "[link] CACHE MISS for renderer.lib", "[link] rebuilt renderer.lib", "BUILD SUCCESSFUL"]
    assert path.read_bytes() == data


def test_downloaded_text_exercises_match_the_html_and_do_not_change_files(tmp_path, capsys, monkeypatch):
    page = (PROMO / "introduction_zh_TW.html").read_text(encoding="utf-8")
    with zipfile.ZipFile(tutorial.FOLDER / tutorial.SNAPSHOTS) as archive:
        folder = tutorial.SNAPSHOT_FOLDER + "/"
        guide = archive.read(folder + "README_zh-TW.md").decode("utf-8")
        data = {name: archive.read(folder + "Search/" + name) for name in tutorial.guide_demo.SEARCH_FILES}
    assert data == tutorial.guide_demo.SEARCH_FILES
    assert "警告" in data["notes.txt"].decode("cp950")
    assert data["build-141.log"].count(b"BUILD FAILED") == 2
    work = tmp_path / "Search"
    work.mkdir()
    for name, text in data.items():
        (work / name).write_bytes(text)
    monkeypatch.chdir(tmp_path)
    commands = re.findall(r"^je-file-tree-cli (search .+)$", guide, re.MULTILINE)
    assert len(commands) == 5
    assert sum("--line-number" in command for command in commands) == 1
    expected_checks = [None, None, None, {"min": None, "max": 0, "passed": False}, {"min": 1, "max": 1, "passed": True}]
    for command, check in zip(commands, expected_checks, strict=True):
        assert f"<pre>je-file-tree-cli {command}</pre>" in page
        code = cli.OVER_BUDGET if check and not check["passed"] else cli.OK
        assert cli.main(shlex.split(command)) == code
        result = capsys.readouterr()
        assert not result.err and all(key not in result.out for key in ("警告", "BUILD FAILED", "BUILD SUCCESSFUL"))
        docs = [json.loads(row) for row in result.out.splitlines()]
        if "--line-number" in command:
            assert len(docs) == 2 and docs[0]["kind"] == "scan"
            match, = docs[1]["matches"]
            assert match["path"] == str(work / "notes.txt") and match["line"] == 4
        else:
            assert len(docs) == 1 and "notes.txt" not in result.out and "build-141.log" not in result.out
        doc = docs[-1]
        assert doc.get("match_check") == check
        assert doc["contents"]["read"] == 2 and doc["count"] == 1 and doc["complete"] is True
    assert {p.name: p.read_bytes() for p in work.iterdir()} == data
