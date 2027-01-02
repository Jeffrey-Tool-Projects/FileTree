"""Film the introduction video and take its pictures: ``py -3 tools/make_intro_media.py``.

The real window is driven over a folder that exists only in memory (``intro_demo``), hidden from the screen.
No file is read, moved or deleted, and nothing of this computer appears. For every language it writes these files:

- ``Description/Promo/Intro/FileTree_intro_<language>.mp4``: the video, captions drawn in, no sound;
- ``Description/Intro/images/<language>/NN-<page>.png``: one picture of every page the video visits;
- ``Description/Promo/Intro/preview_<language>.webp``: a short moving preview for the README.

Needs ``py -3 -m pip install imageio-ffmpeg numpy pillow``. ``--languages en,ja`` limits the languages; each language
runs in a process of its own, ``--jobs`` of them at a time.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter  # noqa: E402
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QMessageBox, QWidget  # noqa: E402

from je_file_tree.core.analysis import category_of, extension_of  # noqa: E402
from je_file_tree.core.formatting import format_size  # noqa: E402
from je_file_tree.core.treemap import Rect, layout  # noqa: E402
from je_file_tree.gui import icon  # noqa: E402
from je_file_tree.gui.chart_palette import PALETTES, STANDARD  # noqa: E402
from je_file_tree.gui.colours import readable_ink  # noqa: E402
from je_file_tree.gui.results_view import (  # noqa: E402
    DASHBOARD_TAB, SUGGESTIONS_PAGE)
from je_file_tree.gui.space_strip import SpaceStrip  # noqa: E402
from je_file_tree.gui.themes import theme_controller  # noqa: E402
from je_file_tree.gui.window_settings import RESULTS_PAGE  # noqa: E402
from tools import intro_demo as demo  # noqa: E402
from tools.intro_film import BACK, FPS, H, INK, W, Encoder, Film, View, draw_line, ease, font, scene  # noqa: E402
from tools.intro_stage import HEIGHT, SCALE, WIDTH, Stage  # noqa: E402
from tools.intro_text import ADDRESS, CHAPTERS, TEXTS  # noqa: E402
from tools.output_folder import inside_repository  # noqa: E402

OUTPUT = ROOT / "Description" / "Promo" / "Intro"
BAR = 32  # title bar, in window units
_COLOURS = PALETTES[STANDARD]
MARKS = ("video", "programs", "archives", "images", "audio", "documents", "code", "video", "programs", "archives",
         "images")  # one file-type colour per chapter
_PREVIEW_W, _PREVIEW_FPS = 960, 12
# chapter -> seconds taken from its start for the moving preview
PREVIEW = (("scan", 1.2, 2.6), ("overview", 1.2, 2.2), ("chart", 1.5, 2.8), ("cleanup", 1.6, 2.4),
           ("question", 2.0, 2.4))
_TITLE_SHARE = .56  # width of the block that carries the title, as in FileTree's icon


class Shoot:
    """The storyboard: one method per chapter, in the order of ``CHAPTERS``."""

    def __init__(self, language: str, scratch: Path, target: Path, program: str) -> None:
        self.language, self.target = language, target
        self.stage = Stage(language, scratch)
        self.text = TEXTS[language]
        self.movie = target / f"FileTree_intro_{language}.mp4"
        self.film = Film(Encoder(program, self.movie), language, (WIDTH, HEIGHT + BAR),
                         [_COLOURS[mark] for mark in MARKS])
        self.icon = icon.draw(128)
        self.dark = False
        self._pictures = 0

    # --- helpers ------------------------------------------------------------

    def snap(self, *, fade: bool = True, picture: str = "", over: QDialog | None = None) -> None:
        """Photograph the window for the film and, with ``picture``, for the picture folder."""
        whole = scene(self.stage.picture(), self.stage.workspace.windowTitle(), self.icon, BAR * SCALE,
                      over=self.stage.picture(over) if over is not None else None,
                      over_title=over.windowTitle() if over is not None else "", dark=self.dark)
        self.film.show(whole, fade=fade)
        if picture:
            self._pictures += 1
            pictures = ROOT / "Description" / "Intro" if self.target == OUTPUT else self.target
            folder = pictures / "images" / self.language
            folder.mkdir(parents=True, exist_ok=True)
            from tools.intro_picture import save_picture  # noqa: PLC0415 - numpy is only needed for the filming
            save_picture(whole, folder / f"{self._pictures:02d}-{picture}.png")

    def at(self, widget: QWidget, point: QPoint | None = None) -> QPointF:
        """A point of the window on the film's stage, below the title bar."""
        return self.stage.spot(widget, point) + QPointF(0, BAR)

    def look(self, widget: QWidget, scale: float) -> View:
        """The camera on ``widget``."""
        return self.film.closer(self.stage.area(widget).translated(0, BAR), scale)

    def begin(self, name: str) -> None:
        """Start a chapter with its caption."""
        self.film.chapter(name, self.text[name])

    def press(self, widget: QWidget, point: QPoint | None = None, *, view: View | None = None,
              double: bool = False) -> None:
        """Move there, press, and let the window answer; the new picture is the caller's to take."""
        self.film.go(cursor=self.at(widget, point), view=view)
        self.film.click()
        self.stage.click(widget, point, double=double)

    def page(self, key: str, *, view: View | None = None) -> None:
        """Open a page from the sidebar."""
        navigation = self.stage.results.navigation
        row = navigation._pages.index(navigation._icon_names.index(key))
        spot = navigation.list.visualItemRect(navigation.list.item(row)).center()
        self.press(navigation.list.viewport(), spot, view=view or self.film.rest)
        self.stage.wait(.5)

    # --- chapters -----------------------------------------------------------

    def run(self) -> None:
        """Film everything and finish the files."""
        self.title()
        for name in CHAPTERS:
            getattr(self, name)()
        self.ending()
        self.film._encoder.close()

    def title(self) -> None:
        """Tiles fall into place around the name."""
        self.film.paint(3.6, lambda painter, now: self._poster(painter, now, "title", ""))

    def ending(self) -> None:
        """The same picture, finished, with the address."""
        self.film.dissolve()
        self.film.paint(4.2, lambda painter, now: self._poster(painter, 3 + now, "end", ADDRESS))

    def home(self) -> None:
        self.film.dissolve()
        self.begin("home")
        self.snap(picture="home")
        self.film.hold(1.0)
        welcome = self.stage.window.welcome
        tile = welcome._places.itemAt(0).widget()
        self.film.go(cursor=self.at(tile), view=self.look(tile, 1.5), seconds=1.2)
        self.film.hold(1.1)
        welcome.blockSignals(True)  # the made-up folder cannot be scanned; the next chapter shows the scan
        self.film.click()
        self.film.hold(.2)

    def scan(self) -> None:
        self.begin("scan")
        results = self.stage.results
        results.begin_scan()
        self.stage.window.pages.setCurrentIndex(RESULTS_PAGE)
        self.stage.window.path_edit.setText(demo.HOME)
        self.film.view = self.film.rest
        for number, (root, progress) in enumerate(demo.growing(self.stage.demo.root)):
            if number == 0:
                results.show_live_root(root)
            results.refresh_live()
            results.charts.invalidate()
            results.show_progress(progress)
            self.stage.wait(.12)
            self.snap(fade=number == 0, picture="scan" if number == 14 else "")  # noqa: PLR2004 - a step midway
            self.film.hold(.16)
        self.film.hold(.3)

    def overview(self) -> None:
        self.begin("overview")
        self.stage.show_results()
        self.stage.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.4)
        self.snap(picture="overview")
        self.film.hold(1.0)
        strip = next(part for part in self.stage.results.findChildren(SpaceStrip) if part.isVisible() and part.tall)
        boxes = [box.center().toPoint() for box in strip.boxes()]
        close = self.look(strip, 1.7)
        self.film.go(cursor=self.at(strip, boxes[0]), view=close, seconds=1.1)
        self.film.hold(.8)
        self.film.go(cursor=self.at(strip, boxes[1]), seconds=.6)
        self.film.hold(.5)
        self.film.go(cursor=self.at(strip, boxes[2]), seconds=.6)
        self.film.hold(1.0)

    def contents(self) -> None:
        self.begin("contents")
        self.page("folder")
        self.snap()
        self.film.hold(.8)
        contents = self.stage.results.contents
        view = contents.tiles
        self.press(view.viewport(), self.stage.row(view, 0), double=True)
        self.stage.wait(.5)
        self.snap()
        self.film.hold(.7)
        self.press(view.viewport(), self.stage.row(view, 0), double=True)
        self.stage.wait(.5)
        self.snap(picture="contents")
        self.film.hold(1.6)

    def chart(self) -> None:
        self.begin("chart")
        results = self.stage.results
        results.select_node(self.stage.demo.root)
        self.page("chart")
        self.stage.click(results.navigation.details)  # the chart gets the room of the details pane
        results._levels_combo.setCurrentIndex(results._levels_combo.findData(4))
        self.stage.wait(.6)
        self.snap(picture="chart")
        self.film.hold(1.2)
        tree_map = results.charts.treemap
        film_file = self._tile("Videos/CI runs/testrun-4k.mp4")
        self.film.go(view=self.look(tree_map, 1.55), cursor=film_file, seconds=1.2)
        self.film.hold(1.0)
        for path in ("Downloads/linux-desktop.iso", "Pictures/Panorama/panorama-1.tif"):
            self.film.go(cursor=self._tile(path), seconds=.7)
            self.film.hold(.6)
        self.film.hold(.5)

    def _tile(self, path: str) -> QPointF:
        tree_map = self.stage.results.charts.treemap
        rect = tree_map._tile_of(self.stage.demo.nodes[path]).rect
        return self.at(tree_map, QPoint(round(rect.x + rect.width / 2), round(rect.y + rect.height * .6)))

    def largest(self) -> None:
        self.begin("largest")
        self.page("largest")
        self.snap(picture="largest")
        self.film.hold(.9)
        table = self.stage.results.largest_table
        advice = self.at(table.viewport(), self.stage.row(table, 2, 2))
        self.film.go(cursor=advice, view=self.look(table, 1.5), seconds=1.1)
        self.film.hold(.6)
        self.film.go(cursor=self.at(table.viewport(), self.stage.row(table, 10, 2)), seconds=.8)
        self.film.hold(1.2)

    def search(self) -> None:
        self.begin("search")
        self.page("search")
        self.snap()
        box = self.stage.results.search.box
        self.press(box, QPoint(120, box.height() // 2))
        for number in range(1, len("build") + 1):
            box.setText("build"[:number])
            self.stage.wait(.1)
            self.snap(fade=False)
            self.film.hold(.12)
        self.stage.wait(1.0)
        self.snap(picture="search")
        self.film.hold(.6)
        self.film.go(view=self.look(self.stage.results.search, 1.45),
                     cursor=self.at(box, QPoint(260, box.height() * 4)))
        self.film.hold(1.4)

    def duplicates(self) -> None:
        self.begin("duplicates")
        panel = self.stage.results.duplicates
        panel._show_result(self.stage.demo.duplicates())
        self.stage.until(lambda: panel._savings is not None, "the space estimate of the duplicates")
        self.page("duplicates")
        self.snap(picture="duplicates")
        self.film.hold(.9)
        copy = self.at(panel.view.viewport(), QPoint(90, 150))
        self.film.go(view=self.look(panel.view, 1.5), cursor=copy, seconds=1.1)
        self.film.hold(1.8)

    def cleanup(self) -> None:
        self.begin("cleanup")
        self.stage.results.cleanup_pages.setCurrentIndex(SUGGESTIONS_PAGE)
        self.page("cleanup")
        self.snap(picture="cleanup")
        self.film.hold(1.0)
        panel = self.stage.results.cleanup
        reason = self.at(panel.view.viewport(), QPoint(160, 60))
        self.film.go(view=self.look(panel.view, 1.45), cursor=reason, seconds=1.1)
        self.film.hold(1.8)

    def question(self) -> None:
        self.begin("question")
        panel = self.stage.results.cleanup
        self.stage.film_dialogs(self._review, self._ask)
        self.film.go(cursor=self.at(panel.select_all), view=self.film.rest)
        self.film.click()
        panel.select_all_entries()  # opens the review and then the question, both filmed by the two calls below
        self.stage.wait(.3)
        self.snap()
        self.film.hold(.2)

    def _review(self, dialog: QDialog) -> None:
        dialog.model.toggle_all()
        self.stage.wait(.6)
        self.snap(over=dialog, picture="review")
        self.film.hold(1.6)
        self._press_button(dialog, dialog.buttons.button(QDialogButtonBox.StandardButton.Ok))

    def _ask(self, dialog: QMessageBox) -> None:
        self.snap(over=dialog, picture="question")
        cancel = dialog.button(QMessageBox.StandardButton.No)
        self.film.go(cursor=self._over(dialog, cancel), view=View(WIDTH / 2, (HEIGHT + BAR) / 2, 1.9), seconds=1.1)
        self.film.hold(1.9)
        self.film.click()

    def _over(self, dialog: QDialog, widget: QWidget) -> QPointF:
        """A point of a dialog that stands in the middle of the window."""
        corner = QPointF((WIDTH - dialog.width()) / 2, max(BAR, (HEIGHT + BAR - dialog.height() - BAR) / 2) + BAR)
        return self.stage.spot(widget, top=dialog) + corner

    def _press_button(self, dialog: QDialog, button: QWidget) -> None:
        self.film.go(cursor=self._over(dialog, button), seconds=.7)
        self.film.click()

    def looks(self) -> None:
        self.begin("looks")
        self.film.view = self.film.rest
        self.stage.results.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.stage.wait(.5)
        self.film.go(cursor=QPointF(WIDTH * .62, HEIGHT * .86), seconds=.5)
        self.snap()
        self.film.hold(.5)
        self.dark = True
        theme_controller().apply("dark")
        self.stage.wait(.8)
        self.snap(picture="dark")
        self.film.hold(1.2)
        others = [code for code in TEXTS if code != self.language]
        for code in others:
            self.stage.window.change_language(code)
            self.stage.wait(.5)
            self.snap()
            self.film.hold(.55)

    # --- title and end ------------------------------------------------------

    def _poster(self, painter: QPainter, now: float, key: str, address: str) -> None:
        """A treemap whose largest block carries the name; the other blocks arrive largest first."""
        gap, share = 6, W * _TITLE_SHARE
        painter.fillRect(QRectF(gap, gap, share - 1.5 * gap, H - 2 * gap), BACK)
        found = layout(self.stage.demo.root, Rect(share, gap, W - share - gap, H - 2 * gap), padding=2.5, min_side=16)
        opened = {tile.node if tile.grouped else tile.node.parent for tile in found}
        tiles = sorted((tile for tile in found if tile.grouped or tile.node not in opened),
                       key=lambda tile: -tile.rect.area)
        for number, tile in enumerate(tiles):
            age = min(1.0, max(0.0, (now - .15 - 1.7 * (number / len(tiles)) ** .6) / .5))
            if age:
                self._block(painter, tile, ease(age))
        name, line = self.text[key]
        painter.setOpacity(min(1.0, .45 + now * 1.8))
        painter.drawImage(QRectF(150, 300, 148, 148), icon.draw(296))
        draw_line(painter, QPointF(144, 610), name, font("en", 132, QFont.Weight.DemiBold), INK)
        painter.setOpacity(min(1.0, max(0.0, (now - .8) / .5)))
        draw_line(painter, QPointF(152, 704), line, font(self.language, 48), QColor("#60e8c9"), share - 220)
        if address:
            draw_line(painter, QPointF(152, 786), address, font("en", 36, QFont.Weight.DemiBold), INK, share - 220)
        painter.setOpacity(1)

    def _block(self, painter: QPainter, tile: object, size: float) -> None:
        rect, node = tile.rect, tile.node
        area = QRectF(rect.x, rect.y, rect.width, rect.height).adjusted(1.5, 1.5, -1.5, -1.5)
        inset = (1 - size) / 2
        area.adjust(area.width() * inset, area.height() * inset, -area.width() * inset, -area.height() * inset)
        file = node
        while file.is_dir:  # small files share one block: it takes the colour of the largest of them
            file = file.children[0]
        colour = QColor(_COLOURS[category_of(extension_of(file.name))])
        painter.setOpacity(size)
        painter.fillRect(area, colour)
        if size == 1 and not node.is_dir and rect.width > 130 and rect.height > 64:  # noqa: PLR2004 - room for two lines of 20 pixels
            ink = readable_ink(colour)
            draw_line(painter, QPointF(area.x() + 10, area.y() + 28), node.name, font("en", 20, QFont.Weight.DemiBold),
                      ink, area.width() - 20)
            draw_line(painter, QPointF(area.x() + 10, area.y() + 54), format_size(node.size), font("en", 20), ink,
                      area.width() - 20)
        painter.setOpacity(1)


def make_preview(program: str, movie: Path, chapters: dict[str, int], target: Path) -> None:
    """Cut the short moving preview out of the finished video."""
    cuts = [(chapters[name] / FPS + start, length) for name, start, length in PREVIEW]
    parts = "".join(f"[0:v]trim=start={start:.3f}:duration={length},setpts=PTS-STARTPTS[p{number}];"
                    for number, (start, length) in enumerate(cuts))
    joined = "".join(f"[p{number}]" for number in range(len(cuts)))
    graph = f"{parts}{joined}concat=n={len(cuts)}:v=1,fps={_PREVIEW_FPS},scale={_PREVIEW_W}:-2:flags=lanczos"
    subprocess.run([program, "-y", "-loglevel", "error", "-i", str(movie), "-filter_complex", graph,  # noqa: S603
                    "-c:v", "libwebp_anim", "-loop", "0", "-quality", "62", "-compression_level", "4", "-an",
                    str(target)], check=True)


def film_language(language: str, target: Path) -> None:
    """Film one language in this process."""
    import imageio_ffmpeg  # noqa: PLC0415 - only this tool needs it
    program = imageio_ffmpeg.get_ffmpeg_exe()
    target.mkdir(parents=True, exist_ok=True)
    os.environ["QT_SCALE_FACTOR"] = str(SCALE)  # read once, when the first window is made
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="filetree-intro-", ignore_cleanup_errors=True) as scratch:
        shoot = Shoot(language, Path(scratch), target, program)
        try:
            shoot.run()
        except Exception:  # noqa: BLE001 - whatever went wrong is printed and ends this process
            traceback.print_exc()  # a half-driven window cannot be closed cleanly, so leave without Qt's teardown
            sys.stderr.flush()
            os._exit(1)
        make_preview(program, shoot.movie, dict(shoot.film.chapters), target / f"preview_{language}.webp")
        length, took = shoot.film.frames / FPS, time.monotonic() - started
        sys.stdout.write(f"{language}: {length:.1f} s of video in {took:.0f} s\n")
        sys.stdout.flush()
        shoot.stage.close()


def main() -> int:
    """Film the chosen languages, several at a time."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--languages", default=",".join(TEXTS), help="comma-separated codes (default: all)")
    parser.add_argument("--jobs", type=int, default=3, help="languages filmed at the same time (default: 3)")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="folder for the results, in this repository")
    options = parser.parse_args()
    target = inside_repository(options.output)
    languages = [code.strip() for code in options.languages.split(",") if code.strip()]
    unknown = [code for code in languages if code not in TEXTS]
    if unknown or not languages:
        parser.error(f"unknown language: {', '.join(unknown) or 'none given'}")
    if len(languages) == 1:
        film_language(languages[0], target)
        return 0

    def run(code: str) -> int:
        return subprocess.run([sys.executable, __file__, "--languages", code, "--output", str(target)],  # noqa: S603
                              check=False).returncode

    with ThreadPoolExecutor(max(1, options.jobs)) as pool:
        return max(pool.map(run, languages))


if __name__ == "__main__":
    raise SystemExit(main())
