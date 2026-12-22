"""Take the pictures of the illustrated tutorial again: ``py -3 tools/make_tutorial_pictures.py``.

The hidden window of the feature videos is driven over the made-up folder ``D:\\Games`` (``tutorial_demo``). Below
``Description/Promo/`` it writes the 21 numbered pictures of ``introduction_zh_TW.html`` and ``.txt`` and the picture
of the main window. Then both archives are packed again: the pictures for the forum, and the bundle of everything
below ``Description/`` that a post needs.

After a change to a text, a subtitle or a video only the archives have to follow: ``--pack``.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import os
from pathlib import Path
import sys
import tempfile
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QDialog, QScrollArea, QTreeWidgetItemIterator, QWidget  # noqa: E402

from je_file_tree.core import capacity  # noqa: E402
from je_file_tree.core.automation import Automation  # noqa: E402
from je_file_tree.core.background import MonitorConfig  # noqa: E402
from je_file_tree.core.folder_budgets import observe_budgets  # noqa: E402
from je_file_tree.core.review_queue import Source  # noqa: E402
from je_file_tree.gui import icon  # noqa: E402
from je_file_tree.gui.background_settings import CONFIG_KEY  # noqa: E402
from je_file_tree.gui.results_view import DASHBOARD_TAB, SUGGESTIONS_PAGE  # noqa: E402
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
BUNDLE = "FileTree_zh-TW_2026-12-16.zip"
BUNDLED = (FORUM, "Promo/introduction_zh_TW.html", "Promo/introduction_zh_TW.txt", "Video/FileTree_Full_zh-TW.mp4",
           "Video/FileTree_Full_zh-TW.srt", "Video/FileTree_zh-TW.mp4", "Video/FileTree_zh-TW.srt",
           "Bahamut_Update_zh_TW.txt", *(f"Promo/images/{name}" for name in NAMES))
_DIALOG = round(WIDTH * .7), round(HEIGHT * .9)  # the same on every screen; small ones cut the buttons off
_NEEDED = 24  # gigabytes between what is free and what the update of the story asks for
_BUDGETS = (("下載檔案", "Downloads", 20), ("遊戲影片", "Clips", 10), ("模組", "Mods", 15))


class TutorialStage(GuideStage):
    """The window of the feature videos with the game folder in it."""

    data = demo

    def make_demo(self) -> Demo:
        """The game folder on a drive that is nearly full."""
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
        """Take the pictures ``names``."""
        for name in names:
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
        self.results.select_node(self.stage.demo.nodes["Downloads"])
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

    def match(self) -> None:
        panel = self.results.duplicates
        panel._show_result(demo.duplicates(self.stage.demo))
        self.stage.until(lambda: panel._savings is not None, "the space estimate of the duplicates")
        self.stage.wait(.6)  # until the status bar no longer counts that estimate as a running task
        self.open("duplicates")
        panel.view.expandAll()
        self.save("match")

    def media(self) -> None:
        self.stage.window.show_media_distribution()
        page = self.results.media_page.findChild(QDialog)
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

    def cache(self) -> None:
        self.results.cleanup_pages.setCurrentIndex(SUGGESTIONS_PAGE)
        self.open("cleanup")
        self.save("cache")

    def target(self) -> None:
        self.dialog("target", self.stage.window.show_reclaim, self._ask)

    def plan(self) -> None:
        def prepare(dialog: QDialog) -> None:
            self._ask(dialog)
            wanted = {self.stage.demo.nodes[path].path for path in demo.INSTALLERS}
            entries = QTreeWidgetItemIterator(dialog.tree)
            while item := entries.value():
                if item.text(0) in wanted:
                    item.setCheckState(0, Qt.CheckState.Checked)
                entries += 1

        self.dialog("plan", self.stage.window.show_reclaim, prepare)

    def _ask(self, dialog: QDialog) -> None:
        """Ask the planner for the space the update still needs."""
        dialog.preset.setCurrentIndex(dialog.preset.findText("自訂", Qt.MatchFlag.MatchStartsWith))
        dialog.custom.setValue(_NEEDED)
        self.stage.wait(.2)

    def _queue(self) -> None:
        self.stage.window.review_queue.add([self.stage.demo.nodes[path] for path in demo.INSTALLERS], Source.RECLAIM)
        self.stage.wait(.2)

    def review(self) -> None:
        self._queue()
        self.open("review")
        self.save("review")

    def confirm(self) -> None:
        """The review with both installers ticked; it is cancelled, so the last question never opens."""
        def prepare(dialog: QDialog) -> None:
            model = dialog.model
            for row in range(model.rowCount()):
                model.setData(model.index(row, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)

        self._queue()
        self.dialog("confirm", self.stage.window.review_queue.review, prepare)

    # --- 6: comparing and reports ---------------------------------------------------

    def compare(self) -> None:
        changes = self.results.changes
        self.results.compare_saved(demo.saved_scan(self.stage.demo, self.stage.now))
        self.stage.until(lambda: not changes.busy and bool(changes.changes), "the changes")
        changes.cards.set_mode("details")  # the list, whose columns show both sizes in full
        self.save("compare")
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
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.dialog("export", self.stage.window.show_palette, lambda dialog: dialog.box.setText("匯出"))

    # --- 7 and 8: disks, schedules and the workspace ----------------------------------

    def disks(self) -> None:
        def prepare(dialog: QDialog) -> None:
            self.stage.wait(.8)
            dialog.disk_view.selectRow(1)

        self.dialog("disks", self.stage.window.show_disks, prepare)

    def budget(self) -> None:
        workspace, root = self.stage.workspace, self.stage.demo.root
        store = workspace.budgets
        for name, place, limit in _BUDGETS:
            store.put(name, f"{demo.HOME}\\{place}", limit * GB)
        store.publish(observe_budgets(root, self.results.outcome.capacity.coverage, store.ticket(), self.stage.now))
        self.stage.window.show_folder_budgets()
        workspace._budget_dialog.resize(*_DIALOG)
        workspace._budget_dialog.name.setFocus()
        self.save("budget", workspace._budget_dialog)
        workspace._budget_dialog.reject()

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


def pack(folder: Path = FOLDER) -> list[str]:
    """Pack both archives again where a member changed; returns the names of the archives written."""
    written = []
    for name in (FORUM, BUNDLE):  # in this order: the first is a member of the second
        if not up_to_date(name, folder):
            fresh = (folder / name).with_suffix(".tmp")
            with zipfile.ZipFile(fresh, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as new:
                for member, path in _members(name, folder).items():
                    new.write(path, member)
            fresh.replace(folder / name)
            written.append(name)
    return written


def up_to_date(archive: str, folder: Path = FOLDER) -> bool:
    """Whether ``archive`` holds exactly the present files; Git may have changed the line ends of texts."""
    def content(name: str, data: bytes) -> bytes:
        return data.replace(b"\r\n", b"\n") if name.endswith((".html", ".txt", ".srt")) else data

    members = _members(archive, folder)
    if not (folder / archive).exists():
        return False
    with zipfile.ZipFile(folder / archive) as old:
        return old.namelist() == list(members) and all(
            content(name, old.read(name)) == content(name, path.read_bytes()) for name, path in members.items())


def _members(archive: str, folder: Path) -> dict[str, Path]:
    """The files of an archive by their names in it."""
    if archive == FORUM:
        return {name: folder / "Promo" / "images" / name for name in NAMES}
    return {name: folder / name for name in BUNDLED}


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
    """Take the pictures and pack the archives; with ``--draft`` only the pictures, somewhere else."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pictures", nargs="*", choices=[[], *PICTURES], help="only these pictures (default: all)")
    parser.add_argument("--draft", type=Path, help="write the pictures into this folder and leave Description/ alone")
    parser.add_argument("--pack", action="store_true", help="only pack the archives again")
    options = parser.parse_args()
    names = tuple(name for name in PICTURES if not options.pictures or name in options.pictures)
    if not options.pack:
        images = inside_repository(options.draft or FOLDER / "Promo" / "images")
        shoot(images, names)
        if options.draft:
            return 0
        (FOLDER / MAIN_WINDOW).write_bytes((images / NAMES[0]).read_bytes())
    sys.stdout.write(f"Packed: {', '.join(pack()) or 'nothing, both archives are up to date'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
