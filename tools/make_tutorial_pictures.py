"""Take the pictures of the illustrated tutorial again: ``py -3 tools/make_tutorial_pictures.py``.

Capture the 21 numbered pictures for the illustrated tutorial and Facebook clips in Description/Promo/images.
The comparison picture also updates the HTML examples and the companion pair of synthetic scans.
Use --pack to update only the picture archive. The videos and post text are distributed separately.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QDialog, QScrollArea, QTreeWidgetItemIterator, QWidget  # noqa: E402

from je_file_tree.core import capacity  # noqa: E402
from je_file_tree.core import export  # noqa: E402
from je_file_tree.core.automation import Automation  # noqa: E402
from je_file_tree.core.background import MonitorConfig  # noqa: E402
from je_file_tree.core.change_page import ChangePage, ScanStamp, write_change_page  # noqa: E402
from je_file_tree.core.change_report import collect_changes  # noqa: E402
from je_file_tree.core.compare import iter_changes  # noqa: E402
from je_file_tree.core.coverage import coverage_of  # noqa: E402
from je_file_tree.core.dev_tools import dev_tools  # noqa: E402
from je_file_tree.core.folder_budgets import observe_budgets  # noqa: E402
from je_file_tree.core.growth import check_growth  # noqa: E402
from je_file_tree.core.growth_input import parse_limits  # noqa: E402
from je_file_tree.core.inventory_page import InventoryPage, write_inventory_page  # noqa: E402
from je_file_tree.core.pacing import TaskControl  # noqa: E402
from je_file_tree.core.projects import ProjectInventory  # noqa: E402
from je_file_tree.core.review_queue import Source  # noqa: E402
from je_file_tree.gui import icon, media_distribution  # noqa: E402
from je_file_tree.gui.background_settings import CONFIG_KEY  # noqa: E402
from je_file_tree.gui.page_history import PageHistory  # noqa: E402
from je_file_tree.gui.results_view import DASHBOARD_TAB, SUGGESTIONS_PAGE  # noqa: E402
from je_file_tree.report_files import change_labels, inventory_labels  # noqa: E402
from tools import guide_demo  # noqa: E402
from tools import tutorial_demo as demo  # noqa: E402
from tools.guide_stage import GuideStage  # noqa: E402
from tools.guide_text import LANGUAGE  # noqa: E402
from tools.intro_demo import Demo, GB  # noqa: E402
from tools.intro_film import scene  # noqa: E402
from tools.intro_stage import HEIGHT, SCALE, WIDTH  # noqa: E402
from tools.make_intro_media import BAR  # noqa: E402
from tools.output_folder import inside_repository  # noqa: E402

FOLDER = ROOT / "Description"
PICTURES = ("overview", "downloads", "chart", "largest", "types", "search", "match", "media", "programs", "cache",
            "target", "plan", "review", "confirm", "compare", "history", "export", "disks", "budget", "schedule",
            "templates")
NAMES = tuple(f"{number:02d}-{name}.png" for number, name in enumerate(PICTURES, 1))
MAIN_WINDOW = "Promo/main_window_zh-TW.png"  # the same picture as the first one
FORUM = "Promo/FileTree-Bahamut-zh-TW.zip"
EXAMPLE = "Promo/FileTree_Changes_zh-TW.html"
SHARED_EXAMPLE = "Promo/FileTree_Changes_Shared_zh-TW.html"
FILTER_EXAMPLE = "Promo/FileTree_Changes_Filter_zh-TW.html"
INVENTORY_EXAMPLE = "Promo/FileTree_Inventory_zh-TW.html"
SNAPSHOTS = "Promo/FileTree_Build_Check_zh-TW.zip"
SNAPSHOT_FOLDER = "FileTree-Build-Check"
_EXAMPLE_LIMITS = "1GiB\nArtifacts=200MiB\n"
_FILTER_LIMITS = _EXAMPLE_LIMITS + "BuildLab=0\nscratch=0\n"
_EXAMPLE_TIME = datetime(2026, 12, 30, 12, 30, tzinfo=UTC)
_DIALOG = round(WIDTH * .7), round(HEIGHT * .9)  # the same on every screen; small ones cut the buttons off
_NEEDED = 24  # gigabytes between what is free and what the build of the story asks for
_BUDGETS = (("建置產物", "Artifacts", 20), ("測試錄影", "Clips", 10), ("開發專案", "Projects", 15))


class _ExampleMediaRead(TaskControl):
    """Use a stable duration for the in-memory survey, just like the simulated scan."""

    @property
    def elapsed(self) -> float:
        return .1


class TutorialStage(GuideStage):
    """The window of the feature videos with the development tool folder in it."""

    data = demo

    def make_demo(self) -> Demo:
        """Use the same two weeks as the report and the downloadable snapshots."""
        self.now = _EXAMPLE_TIME.timestamp()
        self.app.setCursorFlashTime(0)  # Only this capture process. A blinking caret varies between shots.
        capacity._usage = lambda _path: (demo.DISK_TOTAL, demo.DISK_TOTAL - demo.DISK_FREE, demo.DISK_FREE, 0)
        return super().make_demo()


class Tutorial:
    """One method per picture, in the order of ``PICTURES``; each opens its page itself."""

    def __init__(self, scratch: Path, folder: Path) -> None:
        self.stage = TutorialStage(LANGUAGE, scratch)
        self.folder = folder
        self.icon = icon.draw(128)
        self.stage.show_results()

    def run(self, names: tuple[str, ...]) -> None:
        """Keep the same background when a picture is taken separately or as part of the set."""
        for name in names:
            if name in ("export", "disks", "budget", "schedule", "templates"):
                self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
                self.results.navigation.history = PageHistory()
                self.results.navigation._visited(DASHBOARD_TAB)
            getattr(self, name)()
            sys.stdout.write(f"{name}\n")
            sys.stdout.flush()

    # --- helpers ------------------------------------------------------------

    @property
    def results(self) -> QWidget:
        """The results page of the window."""
        return self.stage.results

    def save(self, name: str, over: QDialog | None = None) -> None:
        """Write the window, with the dialog ``over`` in front of it, as the picture ``name``."""
        from tools.intro_picture import save_picture  # noqa: PLC0415 - numpy is only needed for the pictures
        for _ in range(2):  # texts are set first, and only then get the width they need
            self.stage.wait(.15)
        whole = scene(self.stage.picture(), self.stage.workspace.windowTitle(), self.icon, BAR * SCALE,
                      over=self.stage.picture(over) if over is not None else None,
                      over_title=over.windowTitle() if over is not None else "")
        save_picture(whole, self.folder / NAMES[PICTURES.index(name)])

    def open(self, key: str) -> None:
        """Open the page whose icon is called ``key``."""
        navigation = self.results.navigation
        index = navigation._icon_names.index(key)
        entry = navigation.list.item(navigation._pages.index(index))
        if entry.isHidden():  # it is in the menu of further pages
            navigation._open(index)
        else:
            self.stage.click(navigation.list.viewport(), navigation.list.visualItemRect(entry).center())
        self.stage.wait(.4)

    def dialog(self, name: str, opener: Callable[[], object], prepare: Callable[[QDialog], None]) -> None:
        """Take the picture ``name`` of the dialog that ``opener`` opens; afterwards it is cancelled."""
        def filming(dialog: QDialog) -> None:
            dialog.resize(*_DIALOG)
            self.stage.wait(.1)
            prepare(dialog)
            self.save(name, dialog)

        self.stage.dialog(opener, filming)
        self.stage.wait(.1)

    # --- 1 and 2: first steps and large files ---------------------------------

    def overview(self) -> None:
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.save("overview")

    def downloads(self) -> None:
        self.results.select_node(self.stage.demo.nodes["Artifacts"])
        self.open("folder")
        self.save("downloads")
        self.results.select_node(self.stage.demo.root)

    def chart(self) -> None:
        results = self.results
        results.select_node(self.stage.demo.root)
        results._levels_combo.setCurrentIndex(results._levels_combo.findData(3))
        self.open("chart")
        self.save("chart")

    def largest(self) -> None:
        self.open("largest")
        self.save("largest")

    def types(self) -> None:
        self.open("types")
        self.save("types")

    def search(self) -> None:
        self.open("search")
        self.results.search.box.setText("size:>5GB ext:zip,7z")
        self.stage.wait(.9)
        self.save("search")

    # --- 3 and 4: copies, media and programs ------------------------------------

    def _duplicates(self) -> None:
        panel = self.results.duplicates
        if not panel.verified_groups:
            panel._show_result(demo.duplicates(self.stage.demo))
            self.stage.until(lambda: panel._savings is not None, "the space estimate of the duplicates")
            self.stage.wait(.6)  # until the status bar no longer counts that estimate as a running task

    def match(self) -> None:
        self._duplicates()
        self.open("duplicates")
        self.results.duplicates.view.expandAll()
        self.save("match")

    def media(self) -> None:
        self.stage.window.show_media_distribution()
        page = self.results.media_page.findChild(QDialog)
        with patch.object(media_distribution, "TaskControl", _ExampleMediaRead):
            page._start()
        self.stage.until(lambda: page.distribution is not None and page.worker is None, "the media survey")
        self.open("media")
        table = page.resolutions_view if hasattr(page, "resolutions_view") else page.tabs.currentWidget().table
        table.setCurrentIndex(table.model().index(0, 0, table.rootIndex()))
        self.save("media")
        page.close_page.click()  # as long as it is open, no other tool may use the scan
        self.stage.wait(.3)

    def programs(self) -> None:
        self.open("programs")
        panel = self.results.programs
        self.stage.until(lambda: panel._result is not None and not panel.busy, "the installed programs")
        self.save("programs")

    # --- 5: cleaning up -----------------------------------------------------------

    def _suggestions(self) -> None:
        # The space planner includes the extra copy of fixtures.zip shown earlier in the tutorial.
        self._duplicates()
        self.results.cleanup_pages.setCurrentIndex(SUGGESTIONS_PAGE)
        self.open("cleanup")

    def cache(self) -> None:
        self._suggestions()
        self.save("cache")

    def target(self) -> None:
        self._suggestions()
        self.dialog("target", self.stage.window.show_reclaim, self._ask)

    def plan(self) -> None:
        def prepare(dialog: QDialog) -> None:
            self._ask(dialog)
            wanted = {self.stage.demo.nodes[path].path for path in demo.BUILDS}
            entries = QTreeWidgetItemIterator(dialog.tree)
            while item := entries.value():
                if item.text(0) in wanted:
                    item.setCheckState(0, Qt.CheckState.Checked)
                entries += 1

        self._suggestions()
        self.dialog("plan", self.stage.window.show_reclaim, prepare)

    def _ask(self, dialog: QDialog) -> None:
        """Ask the planner for the space the build still needs."""
        dialog.preset.setCurrentIndex(dialog.preset.findText("自訂", Qt.MatchFlag.MatchStartsWith))
        dialog.custom.setValue(_NEEDED)
        self.stage.wait(.2)

    @contextmanager
    def _queue(self) -> Iterator[None]:
        window = self.stage.window
        window.review_queue.add([self.stage.demo.nodes[path] for path in demo.BUILDS], Source.RECLAIM)
        try:
            self.stage.wait(.2)
            self.open("review")
            yield
        finally:
            window.review_queue.reset()
            window.statusBar().clearMessage()

    def review(self) -> None:
        with self._queue():
            self.save("review")

    def confirm(self) -> None:
        """The review with both build archives ticked; it is cancelled, so the last question never opens."""
        def prepare(dialog: QDialog) -> None:
            model = dialog.model
            for row in range(model.rowCount()):
                model.setData(model.index(row, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)

        with self._queue():
            self.dialog("confirm", self.stage.window.review_queue.review, prepare)

    # --- 6: comparing and reports ---------------------------------------------------

    def compare(self) -> None:
        changes = self.results.changes
        self.results.compare_saved(demo.saved_scan(self.stage.demo, self.stage.now))
        self.stage.until(lambda: not changes.busy and bool(changes.changes), "the changes")
        changes.cards.set_mode("details")  # the list, whose columns show both sizes in full
        # Leave room for the new limit button and the complete comparison in one line.
        splitter = self.results.splitter
        left, middle, right = splitter.sizes()
        splitter.setSizes([left - 48, middle + 48, right])
        try:
            row = next(i for i, change in enumerate(changes.model.rows()) if change.path == "Artifacts")
            changes.table.selectRow(row)
            self.save("compare")
        finally:
            splitter.setSizes([left, middle, right])
        changes.stop_comparing()

    def history(self) -> None:
        self.open("history")
        page = self.results.history_view()
        self.stage.until(lambda: page.trend is not None, "the scan history")
        page.start_input.setText(demo.period(self.stage.now)[0])
        page.end_input.setText(demo.period(self.stage.now)[1])
        page.apply_button.click()
        self.stage.wait(.5)
        self.save("history")

    def export(self) -> None:
        def select_report(dialog: QDialog) -> None:
            dialog.box.setText("匯出")
            report, = dialog.list.findItems("工程用量", Qt.MatchFlag.MatchContains)
            dialog.list.setCurrentItem(report)

        self.dialog("export", self.stage.window.show_palette, select_report)

    # --- 7 and 8: disks, schedules and the workspace ----------------------------------

    def disks(self) -> None:
        def prepare(dialog: QDialog) -> None:
            self.stage.wait(.8)
            dialog.disk_view.selectRow(1)

        self.dialog("disks", self.stage.window.show_disks, prepare)

    def budget(self) -> None:
        workspace, root = self.stage.workspace, self.stage.demo.root
        store = workspace.budgets
        examples = [store.put(name, f"{demo.HOME}\\{place}", limit * GB) for name, place, limit in _BUDGETS]
        store.publish(observe_budgets(root, self.results.outcome.capacity.coverage, store.ticket(), self.stage.now))
        self.stage.window.show_folder_budgets()
        workspace._budget_dialog.resize(*_DIALOG)
        workspace._budget_dialog.name.setFocus()
        self.save("budget", workspace._budget_dialog)
        workspace._budget_dialog.reject()
        # Hide these badges in the next shot. Only the three rules in the temporary workspace are ours.
        for example in examples:
            store.delete(example.identity)

    def schedule(self) -> None:
        self.stage.workspace.settings.setValue(CONFIG_KEY, MonitorConfig(
            enabled=True, name="每週掃描", interval_hours=24, roots=(demo.HOME,),
            automation=Automation(window_start=2 * 60, window_end=6 * 60, reports=True)).dumps())

        def prepare(dialog: QDialog) -> None:
            area = dialog.findChild(QScrollArea)
            area.ensureWidgetVisible(dialog.end, 0, 90)

        self.dialog("schedule", self.stage.window.configure_background, prepare)

    def templates(self) -> None:
        workspace = self.stage.workspace
        workspace.show_templates()
        workspace._templates_dialog.resize(*_DIALOG)
        workspace._templates_dialog.name.setText("每週整理")
        self.save("templates", workspace._templates_dialog)
        workspace._templates_dialog.reject()


def inventory_example(target: Path) -> None:
    """Recreate the storage report from the video workspace with a fixed cleanup age cutoff."""
    now = _EXAMPLE_TIME.timestamp()
    root = guide_demo.build(now).root
    coverage = coverage_of(root)
    projects = ProjectInventory(root, coverage=coverage, review_limit=0, as_of=now).collect(limit=1)
    page = InventoryPage.from_results(projects, dev_tools(root, coverage=coverage), coverage)
    labels = inventory_labels(LANGUAGE)
    labels["inv_title"] += " · 示範資料"
    write_inventory_page(page, labels, target)


def comparison_example(target: Path, *, shared: bool = False, limits: str = _EXAMPLE_LIMITS) -> None:
    """Build the linked offline report with the real comparison engine and the tutorial's sample limits."""
    now = _EXAMPLE_TIME
    made = demo.build(now.timestamp())
    previous = demo.saved_scan(made, now.timestamp())
    checks = check_growth(previous, made.root, parse_limits(limits))
    report = collect_changes(iter_changes(made.root, previous, breakdown=True), limit=1000)
    stamp = ScanStamp(demo.HOME, now.isoformat(), made.root.size)
    page = ChangePage(ScanStamp.snapshot(previous), stamp, report, breakdown=True, budgets=checks)
    labels = change_labels(LANGUAGE)
    labels["delta_title"] += " · 示範資料"
    write_change_page(page, target, labels, shared=shared)


def _snapshot(made: Demo, saved: str) -> bytes:
    # Keep the fixture identical in every time zone. Only the saved time is relevant here.
    for folder in made.root.iter_nodes():
        if folder.is_dir:
            folder.modified = 0
    root = json.loads("".join(export.folder_json_pieces(made.root, "")))
    data = {"format": export.JSON_FORMAT, "saved": saved, "hard_link_accounting": False, "root": root}
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _member(name: str) -> zipfile.ZipInfo:
    """Use the same timestamp and file attributes on every build host."""
    info = zipfile.ZipInfo(name, _EXAMPLE_TIME.timetuple()[:6])
    info.create_system, info.external_attr = 0, 0x20
    return info


def snapshot_examples(target: Path, *, unpacked: Path | None = None) -> None:
    """Build a reproducible package and optionally unpack the demonstration inputs."""
    today = demo.build(_EXAMPLE_TIME.timestamp())
    old = demo.saved_scan(today, _EXAMPLE_TIME.timestamp())
    before = demo.before_build(datetime.fromisoformat(old.saved).timestamp())
    if before.root.size != old.size:
        raise ValueError("The tutorial's baseline and the downloadable snapshot disagree")
    guide = Path(__file__).with_name("build_check_zh-TW.md").read_text(encoding="utf-8")
    members = {"README_zh-TW.md": guide.encode("utf-8"), "old.json": _snapshot(before, old.saved),
               "today.json": _snapshot(today, _EXAMPLE_TIME.isoformat()), "growth-limits.txt": _EXAMPLE_LIMITS.encode()}
    members.update({f"Search/{name}": data for name, data in guide_demo.SEARCH_FILES.items()})
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        with zipfile.ZipFile(staged, "w") as archive:
            for name, content in members.items():
                archive.writestr(_member(f"{SNAPSHOT_FOLDER}/{name}"), content)
        if not target.exists() or staged.read_bytes() != target.read_bytes():
            staged.replace(target)
    if unpacked is not None:
        unpacked.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=unpacked) as temp:
            for name in ("old.json", "today.json", "growth-limits.txt"):
                output = unpacked / name
                if not output.exists() or output.read_bytes() != members[name]:
                    staged = Path(temp) / name
                    staged.write_bytes(members[name])
                    staged.replace(output)


def pack(folder: Path = FOLDER) -> list[str]:
    """Rebuild the picture archive only when the images have changed."""
    if up_to_date(folder):
        return []
    target = folder / FORUM
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        fresh = Path(temp) / target.name
        with zipfile.ZipFile(fresh, "w") as new:
            for name in NAMES:
                data = (folder / "Promo" / "images" / name).read_bytes()
                new.writestr(_member(name), data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        fresh.replace(target)
    return [FORUM]


def up_to_date(folder: Path = FOLDER) -> bool:
    """Check the contents as well as the names and order of the pictures."""
    if not (folder / FORUM).exists():
        return False
    try:
        with zipfile.ZipFile(folder / FORUM) as old:
            return old.namelist() == list(NAMES) and all(
                old.read(name) == (folder / "Promo" / "images" / name).read_bytes() for name in NAMES)
    except zipfile.BadZipFile:
        return False


def shoot(folder: Path, names: tuple[str, ...]) -> None:
    """Take the pictures ``names`` into ``folder``."""
    os.environ["QT_SCALE_FACTOR"] = str(SCALE)  # read once, when the first window is made
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filetree-tutorial-", ignore_cleanup_errors=True) as scratch:
        tutorial = Tutorial(Path(scratch), folder)
        try:
            tutorial.run(names)
        except Exception:  # noqa: BLE001 - whatever went wrong is printed and ends this process
            traceback.print_exc()  # a half-driven window cannot be closed cleanly, so leave without Qt's teardown
            sys.stderr.flush()
            os._exit(1)
        tutorial.stage.close()


def main() -> int:
    """Take the pictures and pack the images; with ``--draft`` only the pictures, somewhere else."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pictures", nargs="*", choices=[[], *PICTURES], help="only these pictures (default: all)")
    parser.add_argument("--draft", type=Path, help="write the pictures into this folder and leave Description/ alone")
    parser.add_argument("--pack", action="store_true", help="only pack the images again")
    options = parser.parse_args()
    names = tuple(name for name in PICTURES if not options.pictures or name in options.pictures)
    if not options.pack:
        images = inside_repository(options.draft or FOLDER / "Promo" / "images")
        shoot(images, names)
        if options.draft:
            return 0
        if "export" in names:
            inventory_example(FOLDER / INVENTORY_EXAMPLE)
        if "compare" in names:
            comparison_example(FOLDER / EXAMPLE)
            comparison_example(FOLDER / SHARED_EXAMPLE, shared=True)
            comparison_example(FOLDER / FILTER_EXAMPLE, limits=_FILTER_LIMITS)
            snapshot_examples(FOLDER / SNAPSHOTS, unpacked=inside_repository(FOLDER / "Promo" / SNAPSHOT_FOLDER))
        (FOLDER / MAIN_WINDOW).write_bytes((images / NAMES[0]).read_bytes())
    sys.stdout.write(f"Packed: {', '.join(pack()) or 'nothing, pictures are up to date'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
