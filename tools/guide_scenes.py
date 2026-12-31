"""The storyboard of the feature videos: each scene of ``guide_text``, each at most six seconds long."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QImage, QPainter, QTextCursor
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QMenu, QScrollArea, QWidget

from je_file_tree.core.background import MonitorConfig
from je_file_tree.core.export import export_files_csv
from je_file_tree.core.folder_budgets import observe_budgets
from je_file_tree.core.review_queue import Source
from je_file_tree.core.similar_photos import MediaQuality, SimilarPhotoGroup, SimilarPhotoResult
from je_file_tree.core.task_registry import TaskControls, TaskState
from je_file_tree.gui import icon, scan_overview
from je_file_tree.gui.background_settings import CONFIG_KEY
from je_file_tree.gui.dialog_cards import DialogCards
from je_file_tree.gui.index_options import configure_index
from je_file_tree.gui.results_view import DASHBOARD_TAB, SUGGESTIONS_PAGE
from je_file_tree.gui.scan_preferences import ScanOptions
from je_file_tree.gui.scan_presets import ScanPreset, write_presets
from je_file_tree.gui.space_strip import SpaceStrip
from je_file_tree.gui.task_sources import feed_for
from je_file_tree.gui.window_settings import RESULTS_PAGE
from tools import guide_demo, guide_text as text, intro_demo as demo
from tools.guide_examples import EXAMPLES, example
from tools.guide_film import SECONDS, GuideFilm, Track, with_menu
from tools.guide_stage import GuideStage, encoded
from tools.intro_film import BACK, H, View, W, draw_line, ease, font, scene
from tools.intro_stage import HEIGHT, SCALE, WIDTH
from tools.make_intro_media import BAR, Shoot

_TARGET = 20  # gigabytes asked for in the plan
_PIP_STORES = 2
_QUEUED = ("Downloads/linux-desktop.iso", "Downloads/sdk-setup.exe", "Downloads/build-setup.msi",
           "Projects/shop-site/web-141.zip", "Downloads/testrun-4k (1).mp4")
_DENIED = "存取被拒。"
_ERRORS = (("AppData\\Local\\Temp\\locked", _DENIED), ("AppData\\Local\\Sync\\private", _DENIED),
           ("Documents\\Shared\\payroll", _DENIED))


MENU_TOURS = {
    "multi_scan": ("file", "multi_scan"), "fast_scan": ("options", "mft_scan"),
    "owners": ("options", "capture_owners"), "projects": ("tools", "projects"),
    "git_history": ("tools", "git_history"), "virtual_disks": ("tools", "virtual_disks"),
    "problem_files": ("tools", "problem_files"), "special_files": ("tools", "special_files"),
    "file_times": ("tools", "file_times"), "policy": ("options", "cleanup_policy"),
    "undo": ("edit", "recent_actions"), "live_compare": ("file", "live_compare"),
    "offline": ("file", "export_report_page"), "follow_changes": ("options", "follow_changes"),
    "recurring": ("file", "recurring"), "scan_options": ("options", "scan_workers"),
    "local_index": ("options", "local_index"), "shortcuts": ("options", "shortcuts"),
    "help_page": ("help", "help"),
}


class Guide(Shoot):
    """Films the scenes it is given, in order, for every track of the film."""

    def __init__(self, tracks: Sequence[Track], scratch: Path) -> None:  # the introduction opens its own files here
        self.language = text.LANGUAGE
        self.stage = GuideStage(self.language, scratch)
        self.scratch = scratch
        self.text = text.CAPTIONS
        self.film = GuideFilm(tracks, self.language, (WIDTH, HEIGHT + BAR))
        self.icon = icon.draw(128)
        self.dark = False
        self._pictures = 0

    def run(self, names: Sequence[str]) -> None:
        """Film the scenes ``names`` of one chapter."""
        if names[0] != text.SCENES[0]:
            self.stage.show_results()
            self.stage.results.tabs.setCurrentIndex(DASHBOARD_TAB)
            self.stage.wait(.3)
        for name in names:
            self.film.begin(text.SCENES.index(name))
            if name in EXAMPLES:
                self.film.illustrate(lambda painter, now, key=name: example(painter, now, key))
            elif name in MENU_TOURS:
                menu, action = MENU_TOURS[name]
                self.menu_scene("menu_" + menu, self.stage.window._actions[action],
                                "menu_export" if name == "offline" else "")
                self._tool_detail(name)
            else:
                getattr(self, name)()
            self.film.finish(name)

    # --- helpers ------------------------------------------------------------

    def _tool_detail(self, name: str) -> None:
        """Open views backed by the example scan, leaving system actions at their menu entries."""
        window = self.stage.window
        openers = {
            "projects": window.show_projects, "virtual_disks": window.show_virtual_disks,
            "policy": window.edit_cleanup_policy, "local_index": lambda: configure_index(window),
            "shortcuts": window.edit_shortcuts,
        }

        def focus(dialog: QDialog) -> None:
            if name == "projects":
                self._project_ranking(dialog)
                return
            self.stage.wait(.55)
            self.snap(over=dialog)
            self.film.hold(.35)
            self.close_look(dialog, scale=1.30)
            self.film.hold(self.film.left())

        if name in openers:
            self.dialog(openers[name], focus)
        elif name == "help_page":
            window.show_help()
            focus(window._help_dialog)
            window._help_dialog.reject()
        else:
            self.film.go(view=self.camera(self.film.cursor, 1.85), seconds=.8)

    @property
    def results(self) -> QWidget:
        """The results page of the window."""
        return self.stage.results

    @property
    def nodes(self) -> dict:
        """The made-up entries by their path below the home folder."""
        return self.stage.demo.nodes

    def cut(self, over: QDialog | None = None) -> None:
        """Start the scene with the window as it is now; the change of scene already fades."""
        self.film.view = self.film.rest
        self.snap(fade=False, over=over)

    def open(self, key: str) -> None:
        """Start a scene by opening a page from the sidebar, or from the menu of further pages below it."""
        self.cut()
        navigation = self.results.navigation
        index = navigation._icon_names.index(key)
        if not navigation.list.item(navigation._pages.index(index)).isHidden():
            self.page(key)
        else:
            self.film.go(cursor=self.at(navigation.more), view=self.film.rest, seconds=.5)
            self.film.click()
            corner = navigation.more.mapTo(self.stage.workspace, QPoint(0, 0))
            self.choose(navigation.more.menu(), navigation._label(index), corner, above=True)
            navigation._open(index)
            self.stage.wait(.5)
        self.snap()

    def choose(self, menu: QMenu, entry: str, corner: QPoint, *, above: bool = False,
               behind: QImage | None = None, align_right: bool = False) -> tuple[QImage, QPoint]:
        """Show ``menu`` at ``corner`` of the window and move to ``entry``; gives the picture and the menu's end."""
        picture, place = self.stage.menu_picture(menu, entry)
        size = picture.size() / SCALE
        if align_right:
            corner = QPoint(corner.x() - size.width(), corner.y())
        corner = QPoint(corner.x(), max(4, corner.y() - size.height())) if above else corner
        window = behind if behind is not None else scene(
            self.stage.picture(), self.stage.workspace.windowTitle(), self.icon, BAR * SCALE)
        whole = with_menu(window, picture, QPoint(corner.x(), corner.y() + BAR) * SCALE)
        self.film.show(whole, fade=False)
        self.film.go(cursor=QPointF(corner + place.center()) + QPointF(0, BAR), seconds=.5)
        self.film.click()
        return whole, QPoint(corner.x() + size.width(), corner.y() + place.top())

    def point(self, widget: QWidget, at: QPoint | None = None, *, zoom: float = 0, area: QWidget | None = None,
              seconds: float = .9) -> None:
        """Move the cursor to ``widget`` and, with ``zoom``, the camera to ``area`` or the widget itself."""
        self.film.go(cursor=self.at(widget, at), view=self.look(area or widget, zoom) if zoom else None,
                     seconds=seconds)

    def cell(self, view: QWidget, row: int, column: int = 0) -> QPoint:
        """The middle of a visible cell of a list, tree or table."""
        return self.stage.row(view, row, column)

    def type_in(self, field: QWidget, words: str, *, over: QDialog | None = None, pause: float = .05) -> None:
        """Type into ``field`` letter by letter."""
        for number in range(1, len(words) + 1):
            field.setText(words[:number])
            self.stage.wait(.03)
            self.snap(fade=False, over=over)
            self.film.hold(pause)

    def dialog(self, opener: Callable[[], object], filming: Callable[[QDialog], None]) -> None:
        """Film a dialog and hand over a window without it."""
        self.stage.dialog(opener, filming)
        self.stage.wait(.1)

    def close_look(self, dialog: QDialog, widget: QWidget | None = None, at: QPoint | None = None, *,
                   scale: float = 1.45, seconds: float = .9) -> None:
        """Bring the camera close to a dialog and the cursor to one of its widgets."""
        cursor = self._over(dialog, widget or dialog) if at is None else self.spot_over(dialog, widget, at)
        middle = QPointF(WIDTH / 2, (HEIGHT + BAR) / 2)
        towards = middle + (cursor - middle) * .35
        self.film.go(cursor=cursor, view=self.camera(towards, scale), seconds=seconds)

    def spot_over(self, dialog: QDialog, widget: QWidget, at: QPoint) -> QPointF:
        """The point ``at`` of a widget in a dialog."""
        return self._over(dialog, widget) + QPointF(at - widget.rect().center())

    def camera(self, centre: QPointF, scale: float) -> View:
        """A camera on a point that shows no more emptiness than needed."""
        return self.film.closer(QRectF(centre.x() - 1, centre.y() - 1, 2, 2).toRect(), scale)

    def pick(self, combo: QComboBox, position: int, top: QDialog | None = None) -> None:
        """Choose an entry of a drop-down list that was just clicked."""
        combo.setCurrentIndex(position)
        self.stage.wait(.25)
        self.snap(over=top)

    # --- 1: first steps -------------------------------------------------------

    def title(self) -> None:
        self.film.paint(SECONDS, lambda painter, now: self._poster(painter, now, "title", ""))

    def package(self) -> None:
        self.film.view = self.film.rest
        for step in range(1, 4):
            self.film.show(_package(step, self.icon), fade=step > 1)
            self.film.cursor = QPointF(WIDTH * (.02 + .31 * step), HEIGHT * .74)
            self.film.hold(1.2)

    def choose_place(self) -> None:
        welcome = self.stage.window.welcome
        self.cut()
        self.film.hold(.6)
        tile = welcome._places.itemAt(0).widget()
        self.point(tile, zoom=1.45, seconds=1.1)
        self.film.hold(1.0)
        toolbar = self.stage.window._toolbar
        opener = toolbar.widgetForAction(self.stage.window._actions["open"])
        self.film.go(cursor=self.at(opener), view=self.look(opener, 1.45), seconds=1.2)
        self.film.click()

    def live_scan(self) -> None:
        self.results.begin_scan()
        self.stage.window.pages.setCurrentIndex(RESULTS_PAGE)
        self.stage.window.path_edit.setText(demo.HOME)
        self.film.view = self.film.rest
        self._growing(5.4)

    def overview(self) -> None:
        self.stage.errors = [(f"{demo.HOME}\\{path}", reason) for path, reason in _ERRORS]
        self.stage.show_results()
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.4)
        self.cut()
        self.film.hold(.8)
        strip = next(part for part in self.results.findChildren(SpaceStrip) if part.isVisible() and part.tall)
        boxes = [box.center().toPoint() for box in strip.boxes()]
        self.point(strip, boxes[0], zoom=1.6, seconds=1.0)
        self.film.hold(.5)
        for box in boxes[1:3]:
            self.point(strip, box, seconds=.5)
            self.film.hold(.4)

    def contents(self) -> None:
        self.open("folder")
        view = self.results.contents.tiles
        for _ in range(2):
            self.film.hold(.35)
            self.press(view.viewport(), self.cell(view, 0), double=True)
            self.stage.wait(.4)
            self.snap()

    def unread(self) -> None:
        self.open("problems")
        self.film.hold(.6)
        table = self.results.problems_table
        self.point(table.viewport(), QPoint(260, 24), zoom=1.5, area=self.results.tabs)

    # --- 2: large files -------------------------------------------------------

    def chart(self) -> None:
        results = self.results
        results.select_node(self.stage.demo.root)
        results._levels_combo.setCurrentIndex(results._levels_combo.findData(4))
        self.open("chart")
        self.stage.wait(.3)
        self.snap()
        self.film.hold(.4)
        self.film.go(view=self.look(results.charts.treemap, 1.5), cursor=self._tile("Downloads/linux-desktop.iso"),
                     seconds=1.1)
        self.film.hold(.5)
        self.film.go(cursor=self._tile("Videos/CI runs/testrun-4k.mp4"), seconds=.7)

    def other_charts(self) -> None:
        self.cut()
        for mode in ("bars", "sunburst", "tree"):
            self.point(self.results._chart_buttons[mode], seconds=.35)
            self.film.click()
            self.results.set_chart_mode(mode)
            self.stage.wait(.6)
            self.snap()
            self.film.hold(.95)

    def largest(self) -> None:
        self.open("largest")
        self.film.hold(.5)
        table = self.results.largest_table
        self.point(table.viewport(), self.cell(table, 2, 2), zoom=1.45, area=table, seconds=1.0)
        self.film.hold(.5)
        self.point(table.viewport(), self.cell(table, 9, 2), seconds=.8)

    def types(self) -> None:
        self.open("types")
        self.film.hold(.6)
        self.point(self.results.types_table.viewport(), QPoint(220, 60), zoom=1.45, area=self.results.tabs)

    def age(self) -> None:
        self.open("age")
        self.film.hold(.5)
        self.point(self.results.age_table.viewport(), QPoint(260, 70), zoom=1.45, area=self.results.tabs)

    def search(self) -> None:
        self.open("search")
        box = self.results.search.box
        self.press(box, QPoint(120, box.height() // 2))
        self.type_in(box, "testrun-4k", pause=.06)
        self.stage.wait(.9)
        self.snap()
        self.point(box, QPoint(260, box.height() * 4), zoom=1.4, area=self.results.search)

    def conditions(self) -> None:
        box = self.results.search.box
        box.clear()
        self.stage.wait(.6)
        self.film.cursor = self.at(box, QPoint(200, box.height() // 2))
        self.cut()
        self.film.go(view=self.look(self.results.search, 1.4), seconds=.7)
        self.type_in(box, "size:>3GB ext:zip,iso", pause=.035)
        self.stage.wait(.9)
        self.snap()

    def matches(self) -> None:
        self.film.view = self.film.rest
        self.cut()
        search = self.results.search
        view = search.cards.tiles if search.cards.tiles.isVisible() else search.table
        for row, zoom in ((0, 1.45), (1, 0), (2, 0)):
            self.point(view.viewport(), self.cell(view, row), zoom=zoom, area=search if zoom else None, seconds=.8)
            self.film.hold(.7)

    def text_search(self) -> None:
        """Use the real content filter against the two in-memory text files only."""
        self.results.show_search()
        search = self.results.search
        search.box.setText("ext:txt")
        search.rerun()
        names = {"notes.txt", "CMakeLists.txt"}
        self.stage.until(lambda: not search.busy and {node.name for node in search.model.rows()} == names,
                         "the two sample text files")
        self.stage.wait(.2)
        panel = search.contents
        self.film.cursor = self.at(search.box, QPoint(68, search.box.height() // 2))
        self.cut()
        self.film.view = self.look(panel, 1.94)
        self.film.hold(.35)
        self.point(panel.encoding, zoom=2.18, seconds=.64)
        self.film.click()
        panel.encoding.setCurrentIndex(panel.encoding.findData("cp950"))
        self.stage.wait(.1)
        self.snap(fade=False)
        self.film.hold(.32)
        at = QPoint(55, panel.box.height() // 2)
        self.point(panel.box, at, zoom=2.10, area=panel, seconds=.56)
        self.film.click()
        panel.box.setFocus()
        self.type_in(panel.box, "警告", pause=.17)
        self.film.hold(.3)
        self.point(panel.button, zoom=2.14, area=panel, seconds=.56)
        self.film.click()
        panel.button.click()
        self.stage.until(lambda: not panel.worker and search.model.rows() == [self.nodes["Documents/notes.txt"]],
                         "the matching release checklist")
        self.stage.wait(.15)
        self.snap(fade=False)
        view = search.cards.tiles if search.cards.tiles.isVisible() else search.table
        spot = self.at(view.viewport(), self.cell(view, 0))
        centre = (spot + self.at(search.location)) * .5
        self.film.go(cursor=spot, view=self.camera(centre, 1.92), seconds=.53)
        self.film.hold(self.film.left())

    def preview(self) -> None:
        results = self.results
        results.select_node(self.nodes["Pictures/Panorama/panorama-1.tif"])
        results.tabs.setCurrentIndex(0)
        self.stage.wait(.4)
        self.cut()
        self.press(results.details.toggle)
        results.highlights.toggle.setChecked(False)
        preview, body = results.details.preview, results.details.body
        preview.enabled.setChecked(True)
        self._show_preview(preview, body)
        self.point(preview, zoom=1.65, area=results.details, seconds=.7)
        self.film.hold(.65)
        self.film.go(view=self.film.rest, seconds=.34)
        results.show_search()
        self.stage.wait(.3)
        self.snap()
        location = results.search.location
        self.stage.until(lambda: location.isVisible() and location.isEnabled(), "the first matching line")
        self.press(location, view=self.look(location, 2.08))
        self.stage.until(lambda: results.details.node is self.nodes["Documents/notes.txt"], "the matching file")
        self._show_preview(preview, body)
        self.stage.until(lambda: preview.lines.shows_first_hit, "the highlighted warning")
        self.point(preview.lines, zoom=2.4, area=preview.lines, seconds=.56)

    def _show_preview(self, preview: QWidget, body: QScrollArea) -> None:
        """Wait for the preview of the selected file and scroll it into view."""
        self.stage.wait(1.2)
        body.verticalScrollBar().setValue(preview.y() - 4)
        self.stage.wait(.1)
        self.snap()

    # --- 3: duplicates and media ------------------------------------------------

    def duplicates(self) -> None:
        panel = self.results.duplicates
        panel._show_result(self.stage.demo.duplicates())
        self.stage.until(lambda: panel._savings is not None, "the space estimate of the duplicates")
        self.open("duplicates")
        self.film.hold(.5)
        self.point(panel.kind, zoom=1.4, area=panel, seconds=.9)
        self.film.hold(.5)
        self.point(panel.view.viewport(), QPoint(90, 150), seconds=.8)

    def copies(self) -> None:
        panel = self.results.duplicates
        self.cut()
        group = panel.model.index(0, 0)
        panel.view.setCurrentIndex(panel.model.index(1, 0, group))
        self.stage.wait(.2)
        self.snap(fade=False)
        self.film.go(cursor=self.at(panel.compare), seconds=.6)
        self.film.click()

        def filming(dialog: QDialog) -> None:
            dialog.resize(round(WIDTH * .82), round(HEIGHT * .94))
            for side in (dialog.left, dialog.right):
                side.preview.enabled.setChecked(True)
            self.stage.wait(1.4)
            self.snap(over=dialog)
            self.film.hold(.5)
            self.close_look(dialog, dialog.right.keep, scale=1.3)
            self.film.hold(1.6)

        self.dialog(panel.compare_copies, filming)

    def similar(self) -> None:
        panel = self.results.duplicates
        panel.kind.setCurrentIndex(panel.kind.findData("photos"))
        panel._show_result(self._similar_photos())
        self.stage.wait(.5)
        panel.view.expandAll()
        self.stage.wait(.3)
        self.cut()
        self.film.hold(.6)
        self.point(panel.view.viewport(), QPoint(110, 120), zoom=1.45, area=panel.view, seconds=1.0)

    def _similar_photos(self) -> SimilarPhotoResult:
        """Two groups of shots that look alike, each with a small picture."""
        found, small, facts = [], {}, {}
        for first in (118, 263):
            files = [self.nodes[f"Pictures/Camera/IMG_{number:04d}.jpg"] for number in range(first, first + 3)]
            found.append(SimilarPhotoGroup(files, [0, 3, 6]))
            for node in files:
                small[node] = encoded(f"shot {first}")
                facts[node] = MediaQuality(4_032, 3_024, 12, 640, "JPEG")
        return SimilarPhotoResult(found, 424, 0, 8, small, False, facts)

    def media(self) -> None:
        self.stage.window.show_media_distribution()
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.2)
        page = self._media_page()
        page._start()
        self.stage.until(lambda: page.distribution is not None and page.worker is None, "the media survey")
        self.open("media")
        self.film.hold(.5)
        self.point(page.tabs, QPoint(260, 130), zoom=1.4, area=page, seconds=1.0)

    def _media_page(self) -> QDialog:
        return self.results.media_page.findChild(QDialog)

    def media_files(self) -> None:
        page = self._media_page()
        table = page.resolutions_view if hasattr(page, "resolutions_view") else page.tabs.currentWidget().table
        self.cut()
        self.press(table.viewport(), self.cell(table, 0))
        self.stage.wait(.2)
        self.snap(fade=False)
        self.film.go(cursor=self.at(page.details), seconds=.7)
        self.film.click()
        page._open_files()
        self.stage.wait(1.0)
        self.snap()
        self.point(page.file_table.viewport(), QPoint(240, 60), zoom=1.4, area=page, seconds=.9)

    def media_groups(self) -> None:
        page = self._media_page()
        page._back()
        page.tabs.setCurrentWidget(page.group_page)
        page.group_by.setCurrentIndex(page.group_by.findData("media_survey_duration"))
        self.stage.wait(.8)
        self.cut()
        self.film.hold(.8)
        self.point(page.group_by, zoom=1.4, area=page, seconds=.9)
        self.film.click()
        page.group_by.setCurrentIndex(page.group_by.findData("media_survey_codec"))
        self.stage.wait(.8)
        self.snap()

    # --- 4: programs and development ----------------------------------------------

    def programs(self) -> None:
        self.open("programs")
        panel = self.results.programs
        self.stage.until(lambda: panel._result is not None and not panel.busy, "the installed programs")
        self.stage.wait(.3)
        self.snap()
        self.film.hold(.4)
        self.point(panel.drive_filter, zoom=1.4, area=panel, seconds=.9)
        self.film.hold(.5)
        self.point(panel.cards, QPoint(220, 90), seconds=.7)

    def leftovers(self) -> None:
        panel = self.results.programs
        self.cut()
        bar = panel.pages.tabBar()
        self.press(bar, bar.tabRect(1).center())
        self.stage.wait(.4)
        self.snap()
        self.film.hold(.4)
        self.point(panel.leftovers.view.viewport(), QPoint(240, 45), zoom=1.4, area=panel, seconds=.9)

    def models(self) -> None:
        self._survey("ai")

    def git(self) -> None:
        self._survey("git")

    def _project_ranking(self, dialog: QDialog) -> None:
        """Rank eligible builds and trace the first project's size back to its recorded path."""
        dialog.resize(1230, 616)
        self.stage.until(lambda: dialog.model.rowCount() > 0, "the project inventory")
        self.snap(over=dialog)
        self.close_look(dialog, dialog.filters.rank, scale=1.12, seconds=.4)
        self.film.click()
        dialog.filters.rank.setCurrentIndex(dialog.filters.rank.findData("reviewable"))
        self.stage.until(lambda: dialog.model.rowCount() > 0 and dialog.worker.query.order == "reviewable",
                         "projects ranked by eligible bytes")
        self.snap(over=dialog, fade=False)
        toggle = dialog.filters.reviewable
        self.close_look(dialog, toggle, QPoint(8, toggle.height() // 2), scale=1.22, seconds=.45)
        self.film.click()
        toggle.click()
        self.stage.until(lambda: dialog.model.rowCount() > 0 and dialog.worker.query.reviewable_only,
                         "projects with review candidates")
        self.snap(over=dialog, fade=False)
        index = dialog.proxy.index(0, 10)
        point = dialog.view.visualRect(index).center() - QPoint(21, 0)
        self.close_look(dialog, dialog.view.viewport(), point, scale=1.20, seconds=.3)
        self.film.click()
        dialog.view.selectRow(0)
        self.stage.wait(.15)
        self.snap(over=dialog, fade=False)
        self.film.hold(.1)
        self.close_look(dialog, dialog.details, scale=1.08, seconds=.45)
        self.film.click()
        dialog.details.click()
        self.stage.until(lambda: dialog.locations.model.rowCount() > 0, "the selected project's folders")
        self.stage.wait(.15)
        self.snap(over=dialog, fade=False)
        locations = dialog.locations.view
        path = locations.visualRect(dialog.locations.model.index(0, 0))
        self.close_look(dialog, locations.viewport(), path.center() + QPoint(80, 0), scale=1.29, seconds=.45)
        self.film.hold(self.film.left())

    def _survey(self, key: str) -> None:
        self.open(key)
        panel = getattr(self.results, key)
        self.stage.until(lambda: panel._summary is not None and not panel.busy, f"the {key} page")
        self.stage.wait(.3)
        self.snap()
        self.film.hold(.4)
        self.point(panel.cards, QPoint(230, 90), zoom=1.4, area=panel, seconds=.9)

    def dev_tools(self) -> None:
        window = self.stage.window
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.2)
        self.menu_scene("menu_tools", window._actions["dev_tools"])

        def filming(dialog: QDialog) -> None:
            self.stage.until(lambda: dialog.model.rowCount() > 0, "the development tools")
            dialog.resize(1140, 642)
            tool = dialog.filters.tool
            self.stage.wait(.2)
            self.snap(over=dialog)
            self.close_look(dialog, tool, scale=1.14, seconds=.5)
            self.film.click()
            tool.setCurrentIndex(tool.findData("pip"))
            self.stage.until(lambda: dialog.store_model.rowCount() == _PIP_STORES, "both recorded pip stores")
            self.stage.wait(.2)
            self.snap(over=dialog, fade=False)
            self.film.hold(.6)
            minimum = dialog.filters.minimum
            self.close_look(dialog, minimum, scale=1.14, seconds=.35)
            self.film.click()
            minimum.setFocus()
            self.type_in(minimum, "500", over=dialog, pause=.07)
            self.stage.until(lambda: dialog.store_model.rowCount() == 1, "the pip store above 500 MiB")
            self.stage.wait(.15)
            self.snap(over=dialog, fade=False)
            size = dialog.store_model.index(0, 1)
            self.close_look(dialog, dialog.stores.viewport(), dialog.stores.visualRect(size).center(),
                            scale=1.20, seconds=.55)
            self.film.hold(self.film.left())

        self.dialog(window.show_dev_tools, filming)

    def menu_scene(self, key: str, entry: QAction, within: str = "") -> None:
        """Start a scene by choosing ``entry`` from the menu bar, through the submenu ``within`` if given."""
        self.cut()
        window = self.stage.window
        menu, bar = window._menus[key], window.menuBar()
        title = bar.actionGeometry(menu.menuAction())
        self.film.go(cursor=self.at(bar, title.center()), view=self.film.rest, seconds=.45)
        self.film.click()
        corner = bar.mapTo(self.stage.workspace, title.bottomLeft())
        inner = window._menus[within] if within else None
        whole, side = self.choose(menu, (inner.menuAction() if inner else entry).text(), corner)
        if inner is not None:
            self.choose(inner, entry.text(), side, behind=whole)

    # --- 5: cleaning up -------------------------------------------------------------

    def cleanup(self) -> None:
        self.results.cleanup_pages.setCurrentIndex(SUGGESTIONS_PAGE)
        self.open("cleanup")
        self.film.hold(.6)
        view = self.results.cleanup.view
        self.point(view.viewport(), QPoint(160, 60), zoom=1.4, area=view, seconds=1.0)

    def risk(self) -> None:
        tools = self.results.cleanup.tools
        self.cut()
        self.press(tools.kind, view=self.look(self.results.cleanup, 1.35))
        self.pick(tools.kind, 1)
        self.film.hold(.8)
        self.point(self.results.cleanup.view.viewport(), QPoint(180, 70), seconds=.8)

    def target(self) -> None:
        self.results.cleanup.tools.kind.setCurrentIndex(0)
        self.stage.wait(.3)
        self.cut()
        self.film.go(cursor=self.at(self.results.quick_actions.widgetForAction(
            self.stage.window._reclaim_action)), seconds=.6)
        self.film.click()

        def filming(dialog: QDialog) -> None:
            self.snap(over=dialog)
            self.close_look(dialog, dialog.preset, scale=1.35, seconds=.8)
            self.film.click()
            self.pick(dialog.preset, dialog.preset.findText("自訂", Qt.MatchFlag.MatchStartsWith), dialog)
            self.film.go(cursor=self._over(dialog, dialog.custom), seconds=.4)
            for value in (10, 12, 14, 16, 18, _TARGET):
                dialog.custom.setValue(value)
                self.stage.wait(.06)
                self.snap(fade=False, over=dialog)
                self.film.hold(.1)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.show_reclaim, filming)

    def estimate(self) -> None:
        self._planner(self._check_plan)

    def closing(self) -> None:
        def filming(dialog: QDialog) -> None:
            self._plan_items(dialog, self._plan_choice(dialog))
            self.snap(fade=False, over=dialog)
            self.film.hold(.9)
            close = dialog._buttons.button(QDialogButtonBox.StandardButton.Close)
            self.film.go(cursor=self._over(dialog, close), seconds=1.0)
            self.film.hold(.5)
            self.film.click()

        self._planner(filming)
        self.snap()
        self.point(self.results.cleanup.tools.total, seconds=.9)

    def _planner(self, filming: Callable[[QDialog], None]) -> None:
        def prepared(dialog: QDialog) -> None:
            dialog.preset.setCurrentIndex(dialog.preset.findText("自訂", Qt.MatchFlag.MatchStartsWith))
            dialog.custom.setValue(_TARGET)
            self.stage.wait(.2)
            self.cut(over=dialog)
            filming(dialog)

        self.dialog(self.stage.window.show_reclaim, prepared)

    def _plan_choice(self, dialog: QDialog) -> list:
        """The steps of the plan that together reach the target."""
        found, size = [], 0
        for number, step in enumerate(dialog.plan.steps):
            if size < dialog.plan.target:
                found.append(dialog.tree.topLevelItem(number))
                size += step.size
        return found

    def _plan_items(self, dialog: QDialog, items: list) -> None:
        for item in items:
            item.setCheckState(0, Qt.CheckState.Checked)
        for _ in range(2):  # the total is counted again first, and only then gets the width it needs
            self.stage.wait(.15)

    def _check_plan(self, dialog: QDialog) -> None:
        tree = dialog.tree
        self.film.hold(.4)
        for number, item in enumerate(self._plan_choice(dialog)):
            tree.scrollToItem(item)
            self.stage.wait(.05)
            box = QPoint(tree.visualItemRect(item).left() + 10, tree.visualItemRect(item).center().y())
            self.snap(fade=False, over=dialog)
            self.film.go(cursor=self.spot_over(dialog, tree.viewport(), box),
                         view=self.camera(QPointF(WIDTH * .46, HEIGHT * .6), 1.3) if not number else None, seconds=.4)
            self.film.click()
            self._plan_items(dialog, [item])
            self.snap(fade=False, over=dialog)
        self.film.go(cursor=self._over(dialog, dialog.selection), seconds=.5)
        self.film.hold(self.film.left())

    def queue(self) -> None:
        self.stage.window.review_queue.add([self.nodes[path] for path in _QUEUED], Source.RECLAIM)
        self.stage.wait(.2)
        self.open("review")
        self.film.hold(.6)
        self.point(self.results.review_view().table, QPoint(260, 80), zoom=1.4, area=self.results.review_page,
                   seconds=1.0)

    def review(self) -> None:
        """Films the review and stops at the last question, which is always answered No."""
        self.cut()
        self.stage.film_dialogs(self._film_review, lambda _dialog: None)
        self.stage.window.review_queue.review()

    def _film_review(self, dialog: QDialog) -> None:
        self.snap(over=dialog)
        self.film.hold(.4)
        self.film.go(cursor=self._over(dialog, dialog.select_all), seconds=.8,
                     view=self.camera(QPointF(WIDTH / 2, HEIGHT * .45), 1.3))
        self.film.click()
        self._tick(dialog)
        self.snap(over=dialog)
        tiles = dialog.findChild(DialogCards).tiles
        first = tiles.visualRect(tiles.model().index(0, 0))
        self.film.go(cursor=self.spot_over(dialog, tiles.viewport(), QPoint(first.left() + 22, first.center().y())),
                     seconds=.8)
        self.film.click()
        self._tick(dialog, without=0)
        self.snap(over=dialog)
        self.film.hold(self.film.left())

    def _tick(self, dialog: QDialog, without: int | None = None) -> None:
        """Tick every entry of the review except row ``without``."""
        model = dialog.model
        for row in range(model.rowCount()):
            state = Qt.CheckState.Unchecked if row == without else Qt.CheckState.Checked
            model.setData(model.index(row, 0), state, Qt.ItemDataRole.CheckStateRole)
        self.stage.wait(.4)

    def question(self) -> None:
        self.stage.film_dialogs(lambda dialog: self._tick(dialog, without=0), self._film_question)
        self.stage.window.review_queue.review()
        self.stage.wait(.2)

    def _film_question(self, dialog: QDialog) -> None:
        self.cut(over=dialog)
        self.film.hold(.6)
        cancel = dialog.button(dialog.StandardButton.No)
        self.film.go(cursor=self._over(dialog, cancel), view=View(WIDTH / 2, (HEIGHT + BAR) / 2, 1.8), seconds=1.1)
        self.film.hold(self.film.left() - .3)
        self.film.click()

    def bin(self) -> None:
        self.menu_scene("menu_view", self.stage.window._actions["bins"])

        def filming(dialog: QDialog) -> None:
            self.stage.until(lambda: dialog.model.rowCount() > 0, "the Recycle Bins")
            dialog.view.selectRow(0)
            self.stage.wait(.2)
            self.snap(over=dialog)
            self.film.hold(.5)
            self.film.go(cursor=self._over(dialog, dialog.contents_button), seconds=.6)
            self.film.click()
            dialog.show_contents()
            self.stage.until(lambda: dialog.contents.model.rowCount() > 0, "the contents of the Recycle Bin")
            self.stage.wait(.3)
            self.snap(over=dialog.contents)
            self.film.hold(self.film.left())
            dialog.contents.reject()

        self.dialog(self.stage.window.show_bins, filming)

    def restore(self) -> None:
        def filming(dialog: QDialog) -> None:
            self.stage.until(lambda: dialog.model.rowCount() > 0, "the Recycle Bins")
            dialog.show_contents()
            contents = dialog.contents
            self.stage.until(lambda: contents.model.rowCount() > 0, "the contents of the Recycle Bin")
            self.stage.wait(.3)
            self.cut(over=contents)
            self.film.hold(.6)
            self.close_look(contents, contents.cards, QPoint(250, 90), scale=1.25)
            self.film.hold(.7)
            system = next(button for button in contents.findChildren(QWidget)
                          if getattr(button, "text", str)() == "開啟資源回收筒")
            self.film.go(cursor=self._over(contents, system), seconds=.8)
            self.film.hold(self.film.left())
            contents.reject()

        self.dialog(self.stage.window.show_bins, filming)

    def rescan(self) -> None:
        window, results = self.stage.window, self.results
        results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.2)
        window._last_path = demo.HOME
        window._update_actions()
        self.cut()
        self.film.go(cursor=self.at(window._toolbar.widgetForAction(window._actions["rescan"])), seconds=.8)
        self.film.click()
        results.begin_scan()
        self._growing(self.film.left() - .5)
        self.stage.show_results()
        results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.4)
        self.snap()

    def _growing(self, seconds: float) -> None:
        """The scan fills the tree within ``seconds``."""
        results = self.results
        steps = list(range(0, sum(1 for _ in demo.growing(self.stage.demo.root)), 3))
        for number, (root, progress) in enumerate(demo.growing(self.stage.demo.root)):
            if number == 0:
                results.show_live_root(root)
            if number not in steps:
                continue
            results.refresh_live()
            results.charts.invalidate()
            results.show_progress(progress)
            self.stage.wait(.1)
            self.snap(fade=False)
            self.film.hold(seconds / len(steps))

    # --- 6: comparing and reports -----------------------------------------------------

    def export_json(self) -> None:
        self.menu_scene("menu_file", self.stage.window._actions["export_json"], "menu_export")
        self.film.hold(1.4)

    def compare(self) -> None:
        commands = self.results.dashboard.commands
        button = commands.widgetForAction(self.stage.window._actions["compare"])
        self.cut()
        self.film.go(cursor=self.at(button), view=self.look(button, 1.4), seconds=.9)
        self.film.click()
        self.results.compare_saved(guide_demo.saved_scan(self.stage.demo, self.stage.now))
        self.stage.until(lambda: not self.results.changes.busy and bool(self.results.changes.changes), "the changes")
        self.stage.wait(.3)
        self.film.go(view=self.film.rest, seconds=.3)
        self.snap()
        panel = self.results.changes
        self.film.hold(.3)
        self.point(panel.limits_button, zoom=1.28, seconds=.6)
        self.film.click()
        panel.limits_button.click()
        dialog = panel._growth_dialog
        dialog.editor.setPlainText("1GiB\nDownloads=200MiB")
        dialog.editor.moveCursor(QTextCursor.MoveOperation.End)
        self.stage.until(dialog.apply.isEnabled, "the growth limits")
        checks = dialog.preview.checks
        if tuple(row.path for row in checks) != ("", "Downloads") or any(not row.over_by for row in checks):
            raise RuntimeError("The demo should show both limits exceeded")
        dialog.apply.setFocus()
        self.stage.wait(.15)
        self.film.go(view=self.film.rest, seconds=.25)
        self.snap(over=dialog)
        self.close_look(dialog, dialog.table, scale=1.4, seconds=.55)
        self.film.hold(self.film.left() - 1.6)
        arrow = QPoint(dialog.files.width() - 10, dialog.files.height() // 2)
        self.film.go(cursor=self.spot_over(dialog, dialog.files, arrow), seconds=.4)
        self.film.hold(.35)
        self.film.go(cursor=self._over(dialog, dialog.apply), seconds=.55)
        self.film.click()
        dialog.apply.click()
        self.stage.wait(.1)

    def growth(self) -> None:
        changes = self.results.changes
        self.cut()
        self.film.hold(.4)
        self.point(changes.cards, QPoint(230, 60), zoom=1.5, area=changes, seconds=.9)
        self.film.hold(1.1)
        button = changes.html
        self.point(button, QPoint(button.width() - 7, button.height() // 2), zoom=1.65, seconds=.8)
        self.film.click()
        corner = button.mapTo(self.stage.workspace, button.rect().bottomRight())
        self.choose(button.menu(), button.shared.text(), corner, align_right=True)

    def filter_changes(self) -> None:
        panel = self.results.changes
        self.cut()
        self.point(panel.filter_button, seconds=.6)
        self.film.click()
        panel._edit_filters()
        dialog = panel._dialog
        self.stage.wait(.2)
        self.snap(over=dialog)
        self.close_look(dialog, dialog.path, scale=1.65)
        self.type_in(dialog.path, "Downloads", over=dialog, pause=.06)
        self.film.go(cursor=self._over(dialog, dialog.depth), seconds=.4)
        dialog.depth.setValue(2)
        self.snap(over=dialog)
        self.film.go(cursor=self._over(dialog, dialog.breakdown), seconds=.4)
        self.film.click()
        dialog.breakdown.setChecked(True)
        self.snap(over=dialog)
        self.film.go(cursor=self._over(dialog, dialog.apply), seconds=.45)
        self.film.hold(self.film.left())
        dialog.reject()

    def history(self) -> None:
        self.open("history")
        page = self.results.history_page
        self.stage.window.show_history()
        dialog = page.findChild(QDialog)
        self.stage.until(lambda: dialog.trend is not None, "the scan history")
        self.stage.wait(.4)
        self.snap()
        self.film.hold(.4)
        self.point(dialog.chart, zoom=1.4, area=page, seconds=1.0)
        self.film.go(cursor=self.at(dialog.chart, QPoint(dialog.chart.width() - 60, dialog.chart.height() // 3)),
                     seconds=.9)

    def reports(self) -> None:
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.2)
        self.menu_scene("menu_file", self.stage.window._actions["export_report_inventory"], "menu_export")
        self.film.hold(1.2)

    def csv(self) -> None:
        listing = self.scratch / "backup-server.csv"
        files = sorted((node for node in self.stage.demo.root.iter_nodes() if not node.is_dir),
                       key=lambda node: -node.size)
        export_files_csv(files[:400], str(listing))
        self.menu_scene("menu_file", self.stage.window._actions["open_csv"])
        self.results.changes.stop_comparing()  # the list is another computer's
        opener = self.stage.window.csv_opener
        opener.open(str(listing))
        self.stage.until(lambda: not opener.busy, "the file list")
        self.stage.wait(.6)
        self.snap()
        self.film.hold(.5)
        self.point(self.results.largest_table, QPoint(240, 90), zoom=1.35, area=self.results.tabs)

    # --- 7: disks and schedules ---------------------------------------------------------

    def volumes(self) -> None:
        self.menu_scene("menu_view", self.stage.window._actions["volumes"])

        def filming(dialog: QDialog) -> None:
            self.stage.until(lambda: dialog.model.rowCount() > 0, "the drives")
            self.stage.wait(.3)
            self.snap(over=dialog)
            self.film.hold(.5)
            self.close_look(dialog, dialog.view.viewport(), QPoint(420, 30), scale=1.25)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.show_volumes, filming)

    def disks(self) -> None:
        self.menu_scene("menu_view", self.stage.window._actions["disks"])

        def filming(dialog: QDialog) -> None:
            self.stage.wait(.8)
            self.snap(over=dialog)
            self.film.hold(.4)
            self.close_look(dialog, scale=1.25)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.show_disks, filming)

    def budgets(self) -> None:
        workspace = self.stage.workspace
        store = workspace.budgets
        for name, place, limit in (("下載", "Downloads", 20), ("測試錄影", "Videos", 60), ("專案", "Projects", 15),
                                   ("暫存檔", "AppData\\Local\\Temp", 10)):
            store.put(name, f"{demo.HOME}\\{place}", limit * demo.GB)
        root = self.stage.demo.root
        store.publish(observe_budgets(root, self.results.outcome.capacity.coverage, store.ticket(), self.stage.now))
        self.menu_scene("menu_tools", self.stage.window._actions["folder_budgets"])
        self.stage.window.show_folder_budgets()
        dialog = workspace._budget_dialog
        self.stage.wait(.4)
        self.snap(over=dialog)
        self.film.hold(.5)
        self.close_look(dialog, dialog.table.viewport(), QPoint(320, 24), scale=1.25)
        self.film.hold(self.film.left())
        dialog.reject()
        self.stage.wait(.1)

    def schedule(self) -> None:
        self.stage.workspace.settings.setValue(CONFIG_KEY, MonitorConfig(
            enabled=True, roots=(f"{demo.HOME}\\Downloads", f"{demo.HOME}\\Projects")).dumps())
        self.menu_scene("menu_options", self.stage.window._actions["background_monitor"])

        def filming(dialog: QDialog) -> None:
            self.snap(over=dialog)
            self.film.hold(.5)
            self.close_look(dialog, dialog.enabled, scale=1.35)
            self.film.hold(.8)
            bar = dialog.findChild(QScrollArea).verticalScrollBar()
            for step in range(1, 13):  # as if by the mouse wheel, down to the folders
                bar.setValue(round(bar.maximum() * ease(step / 12)))
                self.stage.wait(.02)
                self.snap(fade=False, over=dialog)
                self.film.hold(.05)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.configure_background, filming)

    def tasks(self) -> None:
        registry = feed_for(self.stage.window).registry
        self._fill_tasks(registry)
        self.open("tasks")
        self.film.hold(.5)
        page = self.results.tasks_page
        self.point(page, QPoint(260, 90), zoom=1.4, seconds=1.0)

    def _fill_tasks(self, registry: object) -> None:
        def nothing() -> None:
            """The made-up tasks have no worker."""

        controls = TaskControls(pause=nothing, cancel=nothing)
        for number, (kind, title, target, done, total) in enumerate((
                ("scan", "掃描", "D:\\Media", 48_200, 61_500), ("duplicates", "搜尋重複檔案", demo.HOME, 1_940, 6_430),
                ("media", "讀取圖片與影片", f"{demo.HOME}\\Pictures", 310, 426))):
            task, _new = registry.submit(kind, f"film-{number}", title, target, controls=controls)
            registry.start(task.id)
            registry.progress(task.id, done, total)
        finished, _new = registry.submit("export", "film-done", "匯出 HTML 報表", demo.HOME)
        registry.start(finished.id)
        registry.finish(finished.id, TaskState.DONE)

    def remote(self) -> None:
        self.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.2)
        self.menu_scene("menu_file", self.stage.window._actions["remote_scan"])

        def filming(dialog: QDialog) -> None:
            dialog.host.setText("server.example")
            dialog.user.setText("demo")
            dialog.path.setText("/srv")
            self.stage.wait(.1)
            self.snap(over=dialog)
            self.film.go(cursor=self._over(dialog, dialog.start), seconds=.7)
            self.film.click()
            dialog.begin()
            self.stage.wait(.3)
            self.snap(over=dialog)
            self.stage.until(lambda: not dialog.running, "the other computer")
            self.stage.wait(.2)
            self.snap(over=dialog)
            self.close_look(dialog, dialog.table.viewport(), QPoint(200, 60), scale=1.25)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.show_remote_scan, filming)

    def computers(self) -> None:
        saved = dict(guide_demo.computers(self.stage.now))

        def import_example(file: str, **_options: object) -> scan_overview.ImportedScan:
            label = Path(file).stem
            return scan_overview.ImportedScan(label, saved[label])

        scan_overview.import_scan = import_example

        def filming(dialog: QDialog) -> None:
            self.stage.until(lambda: dialog.table.model().rowCount() > 0, "the saved scans")
            self.stage.wait(.2)
            self.snap(over=dialog)
            self.film.hold(.5)
            self.close_look(dialog, dialog.table.viewport(), QPoint(420, 60), scale=1.25)
            self.film.hold(self.film.left())

        self.menu_scene("menu_file", self.stage.window._actions["scan_overview"])
        self.dialog(lambda: self.stage.window.show_scan_overview([f"{label}.json" for label in saved]), filming)

    # --- 8: the workspace -------------------------------------------------------------------

    def presets(self) -> None:
        folders = (("開發工具", "Tools"), ("專案（含隱藏檔）", "Projects"), ("照片", "Pictures"))
        write_presets(self.stage.window.settings, tuple(
            ScanPreset(name, f"{demo.HOME}\\{place}", ScanOptions()) for name, place in folders))
        self.menu_scene("menu_options", self.stage.window._actions["scan_presets"])

        def filming(dialog: QDialog) -> None:
            self.snap(over=dialog)
            self.close_look(dialog, dialog.list, scale=1.35)
            self.film.click()
            self.pick(dialog.list, 1, dialog)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.configure_scan_presets, filming)

    def templates(self) -> None:
        workspace = self.stage.workspace
        self.cut()
        self.film.hold(.6)
        workspace.show_templates()
        dialog = workspace._templates_dialog
        dialog.name.setText("每週整理")
        self.stage.wait(.4)
        self.snap(over=dialog)
        self.film.hold(.4)
        self.close_look(dialog, dialog.table.viewport(), QPoint(200, 30), scale=1.3)
        self.film.hold(self.film.left())
        dialog.reject()
        self.stage.wait(.1)

    def settings(self) -> None:
        self.menu_scene("menu_options", self.stage.window._actions["settings"])

        def filming(dialog: QDialog) -> None:
            self.snap(over=dialog)
            self.film.hold(.5)
            self.close_look(dialog, scale=1.3)
            self.film.hold(self.film.left())

        self.dialog(self.stage.window.show_settings, filming)

    def low_memory(self) -> None:
        self.menu_scene("menu_options", self.stage.window._actions["low_memory"])
        self.film.hold(.8)

    def palette(self) -> None:
        self.cut()
        self.film.hold(.5)

        def filming(dialog: QDialog) -> None:
            self.snap(over=dialog)
            self.close_look(dialog, scale=1.4, seconds=.7)
            for words in ("重", "重複"):
                dialog.box.setText(words)
                self.stage.wait(.15)
                self.snap(fade=False, over=dialog)
                self.film.hold(.35)
            self.film.hold(self.film.left() - .3)

        self.dialog(self.stage.window.show_palette, filming)

    def end(self) -> None:
        code = _qr_code(text.SITE)
        self.film.paint(SECONDS, lambda painter, now: self._ending(painter, now, code))

    def _ending(self, painter: QPainter, now: float, code: QImage) -> None:
        """The finished title picture with the address and its code in front of the blocks."""
        self._poster(painter, 3 + now, "end", text.SHORT_SITE)
        shown = ease(min(1.0, max(0.0, (now - .3) / .6)))
        side = 560
        area = QRectF(W * .78 - side / 2, H / 2 - side / 2, side, side)
        painter.setOpacity(shown)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(BACK)
        painter.drawRoundedRect(area.adjusted(-34, -34, 34, 34), 18, 18)
        painter.fillRect(area, QColor("#ffffff"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(area.adjusted(44, 44, -44, -44), code)
        painter.setOpacity(1)


def _qr_code(address: str) -> QImage:
    """The address as a QR code, one pixel per module and without a margin."""
    import cv2  # noqa: PLC0415 - only the last scene needs it
    pixels = cv2.QRCodeEncoder.create().encode(address)
    rows = [row for row in pixels if row.min() == 0]
    left = min(int(row.argmin()) for row in rows)
    size = len(rows)
    image = QImage(size, size, QImage.Format.Format_RGB32)
    for y, row in enumerate(rows):
        for x in range(size):
            image.setPixelColor(x, y, QColor("#000000" if row[left + x] == 0 else "#ffffff"))
    return image


def _package(step: int, mark: QImage) -> QImage:
    """The three steps from the download to the running program, the first ``step`` of them visible."""
    image = QImage(WIDTH * SCALE, (HEIGHT + BAR) * SCALE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#eef1f4"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    width, height, top = 720, 780, 340
    ink, soft = QColor("#1b1f24"), QColor("#56606b")
    draw_line(painter, QPointF(120, 220), "三個步驟就能開始使用", font(text.LANGUAGE, 84, QFont.Weight.DemiBold), ink)
    lines = (("下載壓縮檔", "FileTree-<版本>-windows-standalone.zip", "#8250df"),
             ("完整解壓縮", "整個資料夾要放在一起", "#2da44e"),
             ("執行 FileTree.exe", "不用安裝，也不用先裝 Python", "#0f6cbd"))
    for number, (headline, line, colour) in enumerate(lines):
        left = 120 + number * (width + 80)
        painter.setOpacity(1 if number < step else .16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ffffff"))
        painter.drawRoundedRect(QRectF(left, top, width, height), 28, 28)
        painter.setBrush(QColor(colour))
        painter.drawEllipse(QPointF(left + 100, top + 108), 52, 52)
        draw_line(painter, QPointF(left + 84, top + 126), str(number + 1), font("en", 56, QFont.Weight.DemiBold),
                  QColor("#ffffff"))
        _step_picture(painter, number, QRectF(left + 200, top + 200, 320, 260), QColor(colour), mark)
        draw_line(painter, QPointF(left + 60, top + 600), headline, font(text.LANGUAGE, 58, QFont.Weight.DemiBold), ink)
        draw_line(painter, QPointF(left + 60, top + 676), line, font(text.LANGUAGE, 36), soft, width - 120)
    painter.end()
    return image


def _step_picture(painter: QPainter, number: int, area: QRectF, colour: QColor, mark: QImage) -> None:
    """A zipped file, an open folder or the program's icon."""
    if number == 2:  # noqa: PLR2004 - the last of the three steps
        painter.drawImage(QRectF(area.center().x() - 125, area.top(), 250, 250), mark)
        return
    light = colour.lighter(165)
    painter.setBrush(light)
    if number == 1:
        painter.drawRoundedRect(QRectF(area.left(), area.top() + 10, 150, 60), 14, 14)
    painter.drawRoundedRect(area.adjusted(0, 40, 0, 0), 16, 16)
    painter.setBrush(colour)
    if number == 0:
        for tooth in range(7):
            side = 0 if tooth % 2 else -26
            painter.drawRect(QRectF(area.center().x() + side, area.top() + 48 + tooth * 28, 26, 28))
    else:
        painter.drawRoundedRect(area.adjusted(0, 110, 0, 0), 16, 16)
