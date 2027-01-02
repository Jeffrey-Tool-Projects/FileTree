"""Render the Facebook feed and Reels cuts with a 36-second soundtrack.

Run python tools/make_facebook_video.py to reuse the published audio. Supply
--music path/to/score.m4a (AAC, 48 kHz) for the first render. Requires imageio-ffmpeg and Qt.
Use --player-only to rebuild the offline player from the published assets. Add
--story-pdf msedge with Playwright and Edge available to print the one-page guide.
"""

from __future__ import annotations

import argparse
import base64
import html
from pathlib import Path
from string import Template
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)

from je_file_tree.gui import icon  # noqa: E402
from tools.intro_film import FPS, draw_line, ease, font  # noqa: E402
from tools.output_folder import inside_repository  # noqa: E402
from tools.promo_media import PLAYER  # noqa: E402

PROMO = ROOT / "Description" / "Promo"
OUTPUT = PROMO / "Facebook"
STORY_PDF = "FileTree_9_Steps_zh-TW.pdf"
FORMATS = {"Feed": 1350, "Reels": 1920}
WIDTH = 1080
STEP = 4
QUERY = "size:>5GB ext:zip,7z"
MINT, GOLD, PINK = "#66f0c7", "#ffcc76", "#ff987d"
WHITE, SOFT, INK, BLUE = "#f6fbff", "#bcd2e6", "#0b192b", "#203c59"
SCRIPT = (
    ("建置空間還差", "24 GB", "工程師的磁碟空間分析工具", "建置要 70 GB，D 槽只剩 46 GB。"),
    ("最大的檔案", "先別刪", "掃描專案目錄，打開方塊圖。", "54 GB 的虛擬磁碟還在用。"),
    ("兩週內多了 27 GB", "Artifacts", "比對兩次掃描，發現建置產物", "從 4 GB 增加到 31 GB。"),
    ("找出大型壓縮檔", "Ctrl + F", "輸入大小和副檔名，", "只看超過 5 GB 的 ZIP、7z 檔。"),
    ("第 142 版的建置產物", "共 27 GB", "先確認產物庫已有備份，", "也不需要回滾，再勾選本機檔案。"),
    ("設定 24 GB 目標", "多出 3 GB", "勾選後，預估可清出 27 GB。", "這一步只試算，檔案還在。"),
    ("移動之前", "再看一次路徑", "把兩個檔案加入待審清單。", "取消勾選，就能保留該檔案。"),
    ("移到資源回收筒", "還占空間", "確定不用再還原，", "清空資源回收筒後才會釋放空間。"),
    ("工程師的工具", "FileTree", "從貼文連結免費下載，", "先掃描你的專案目錄。"),
)
DURATION = len(SCRIPT) * STEP


def subtitles() -> str:
    def stamp(ms: int) -> str:
        return f"00:{ms // 60000:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    cues = []
    for number, (_, _, a, b) in enumerate(SCRIPT):
        start = number * STEP * 1000
        cues.append(f"{number + 1}\n{stamp(start)} --> {stamp(start + STEP * 1000 - 60)}\n{a}\n{b}\n")
    return "\n".join(cues)


def ramp(now: float, delay: float = 0, duration: float = .5) -> float:
    return ease(min(1., max(0., (now - delay) / duration)))


def box(p: QPainter, x: float, y: float, w: float, h: float, fill: str, r: float = 18) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill))
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def label(p: QPainter, at: tuple[float, float], text: str, size: int, colour: str = WHITE, width: int = 855, *,
          latin: bool = False) -> None:
    face = font("en" if latin else "zh-TW", size, QFont.Weight.Bold)
    draw_line(p, QPointF(*at), text, face, QColor(colour), width)


class Reel:
    """Keep text in the central viewing area in both layouts. UI crops come from the same demo drive."""

    def __init__(self) -> None:
        self.mark = icon.draw(360)
        self.stills = {}
        for num in (3, 6, 12, 14, 15):
            source = next((PROMO / "images").glob(f"{num:02d}-*.png"))
            image = QImage(str(source))
            if (image.width(), image.height()) != (1920, 1128):
                raise ValueError(f"Check the demonstration crop for {source}")
            self.stills[num] = image

    def clip(self, p: QPainter, number: int, origin: tuple[int, int, int, int],
             target: tuple[int, int, int, int], t: float) -> None:
        x, y, w, h = origin
        rect = QRectF(*target)
        scale = min(rect.width() / w, rect.height() / h)
        focus = 1 + .018 * ramp(t, .4, 3.2)
        area = QRectF(0, 0, w * scale * focus, h * scale * focus)
        area.moveCenter(rect.center())
        p.save()
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        p.setClipPath(path)
        p.fillRect(rect, QColor("#ffffff"))
        p.drawImage(area, self.stills[number], QRectF(x, y, w, h))
        p.restore()

    def chart(self, p: QPainter, index: int, t: float) -> None:
        shots = (self._capacity, self._treemap, self._growth, self._query, self._packages, self._estimate,
                 self._review, self._recycle, self._download)
        shots[index](p, t)
        if index in (1, 5, 6):
            anchor = {1: (242, 542), 5: (177, 523), 6: (118, 550)}[index]
            for delay in (1.25, 2.24):
                progress = (t - delay) / .95
                if 0 <= progress < 1:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setOpacity(1 - progress)
                    p.setPen(QPen(QColor("#ff762e"), 8))
                    radius = 15 + 62 * progress
                    p.drawEllipse(QPointF(*anchor), radius, radius)
                    p.setOpacity(1)

    def _capacity(self, p: QPainter, t: float) -> None:
        shown = ramp(t, .25, .85)
        label(p, (92, 572), "D 槽可用空間", 45, SOFT)
        label(p, (92, 710), "46", 132, WHITE, latin=True)
        label(p, (270, 706), "/ 70 GB", 72, SOFT, latin=True)
        box(p, 92, 766, 832, 74, BLUE)
        box(p, 92, 766, 536 * shown + 1, 74, MINT)
        gap_start = 1.05
        if t > gap_start:
            box(p, 640, 766, 284 * ramp(t, gap_start) + 1, 74, PINK)
            label(p, (665, 818), "差 24 GB", 42, INK)

    def _treemap(self, p: QPainter, t: float) -> None:
        self.clip(p, 3, (730, 410, 806, 555), (92, 460, 588, 405), t)
        label(p, (711, 585), "data.vhdx", 38, SOFT, 234, latin=True)
        label(p, (703, 718), "54", 126, GOLD, latin=True)
        label(p, (709, 785), "GB", 57, GOLD, latin=True)

    def _growth(self, p: QPainter, t: float) -> None:
        for i, (value, w, colour) in enumerate((("4 GB", 85, SOFT), ("31 GB", 625, MINT))):
            y = 455 + 94 * i
            box(p, 92, y, 1 + w * ramp(t, .15 + .32 * i, .75), 54, colour, 10)
            label(p, (749, y + 47), value, 51, colour, latin=True)
        self.clip(p, 15, (1507, 406, 395, 109), (92, 659, 833, 230), t)

    def _query(self, p: QPainter, t: float) -> None:
        box(p, 92, 486, 836, 156, "#f0f5fa")
        query = QUERY
        label(p, (124, 584), query[:int(1 + t * 13)], 68, INK, 777, latin=True)
        label(p, (94, 744), "大小", 42, SOFT)
        label(p, (94, 827), "> 5 GB", 65, MINT, latin=True)
        label(p, (532, 744), "副檔名", 42, SOFT)
        label(p, (532, 827), "ZIP / 7z", 65, GOLD, latin=True)

    def _packages(self, p: QPainter, t: float) -> None:
        for i, (name, size) in enumerate((("api-142.zip", "18 GB"), ("web-142.7z", "9 GB"))):
            p.setOpacity(ramp(t, .12 + .4 * i))
            label(p, (92, 505 + 97 * i), name, 55, WHITE, latin=True)
            label(p, (725, 505 + 97 * i), size, 53, MINT, latin=True)
        p.setOpacity(1)
        self.clip(p, 6, (739, 690, 758, 116), (92, 690, 840, 129), t)

    def _estimate(self, p: QPainter, t: float) -> None:
        shown = ramp(t, .25, .85)
        self.clip(p, 12, (344, 465, 362, 52), (92, 460, 839, 121), t)
        label(p, (92, 732), "預估", 48, SOFT)
        label(p, (465, 737), "27 / 24 GB", 74, MINT, latin=True)
        box(p, 92, 790, 836, 55, BLUE)
        box(p, 92, 790, 1 + 737 * shown, 55, MINT)
        surplus_start = 1.1
        if t > surplus_start:
            box(p, 841, 790, 87 * ramp(t, surplus_start), 55, GOLD)

    def _review(self, p: QPainter, t: float) -> None:
        self.clip(p, 14, (303, 307, 551, 239), (92, 472, 843, 366), t)

    def _recycle(self, p: QPainter, t: float) -> None:
        for i, (a, b, colour) in enumerate((("01", "核對後確認移動", SOFT), ("02", "檢查是否需要還原", WHITE),
                                            ("03", "確定後再清空", GOLD))):
            p.setOpacity(ramp(t, .12 + .4 * i))
            y = 523 + i * 144
            label(p, (94, y), a, 62, colour, latin=True)
            label(p, (229, y), b, 57, colour)
        p.setOpacity(1)

    def _download(self, p: QPainter, t: float) -> None:
        p.drawImage(QRectF(86, 469, 232, 232), self.mark)
        label(p, (364, 553), "免費開源", 69, MINT)
        label(p, (364, 650), "繁體中文介面", 54)
        label(p, (94, 810), "Windows    macOS    Linux", 57, WHITE, latin=True)

    def frame(self, frame: int, height: int) -> QImage:
        index, tick = divmod(frame, STEP * FPS)
        t = tick / FPS
        scene = QImage(WIDTH, height, QImage.Format.Format_RGB32)
        p = QPainter(scene)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        backdrop = QLinearGradient(0, 0, WIDTH, height)
        backdrop.setColorAt(0, QColor("#13374a"))
        backdrop.setColorAt(.54, QColor(INK))
        backdrop.setColorAt(1, QColor("#142140"))
        p.fillRect(scene.rect(), backdrop)
        top = 28 if height == FORMATS["Feed"] else 254
        p.translate(0, top)
        accent = (PINK, GOLD, MINT, MINT, MINT, GOLD, MINT, GOLD, MINT)[index]
        for edge in (-1, 1):
            y = -80 if edge < 0 else 1310
            x = 0
            for j, width in enumerate((475, 186, 264, 155)):
                colour = (BLUE, "#205065", "#1f475c", "#1e3853")[(index + j) % 4]
                box(p, x + 3, y if edge > 0 else y - 320, width - 6, 360, colour, 16)
                x += width
        p.drawImage(QRectF(88, 35, 66, 66), self.mark)
        label(p, (169, 87), "FileTree", 48, WHITE, latin=True)
        label(p, (708, 83), "示範資料", 33, SOFT)
        for i in range(len(SCRIPT)):
            x = 92 + i * 94
            box(p, x, 133, 84, 8, BLUE, 4)
            if i <= index:
                box(p, x, 133, 84 if i < index else 84 * t / STEP, 8, accent, 4)
        headline, hero, a, b = SCRIPT[index]
        p.save()
        p.translate(0, 27 * (1 - ramp(t, 0, .38)))
        label(p, (89, 239), headline, 62)
        label(p, (82, 394), hero, 156, accent, 860, latin=hero.isascii())
        p.restore()
        self.chart(p, index, t)
        box(p, 92, 934, 76, 9, accent, 4)
        label(p, (90, 1040), a, 52, WHITE, 855)
        label(p, (90, 1120), b, 52, WHITE, 855)
        if t > STEP - .23 and index < len(SCRIPT) - 1:
            for j, colour in enumerate((BLUE, accent, INK)):
                w = (WIDTH + 1) * ramp(t, STEP - .23 + j * .05, .130)
                p.fillRect(QRectF(0, -top, w, height), QColor(colour))
        p.end()
        return scene


def render(reel: Reel, target: Path, music: Path, height: int) -> None:
    import imageio_ffmpeg  # noqa: PLC0415
    args = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
            "-s", f"{WIDTH}x{height}", "-r", str(FPS), "-i", "-", "-i", str(music), "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-threads", "3", "-preset", "fast", "-crf", "18", "-g", "60", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-t", str(DURATION), "-movflags", "+faststart",
            "-metadata", "title=FileTree｜工程師的磁碟空間分析工具｜建置還差 24 GB", "-y", str(target)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as process:  # noqa: S603
        for frame in range(DURATION * FPS):
            picture = reel.frame(frame, height)
            process.stdin.write(picture.constBits())
        process.stdin.close()
        if process.wait():
            raise RuntimeError(f"Could not encode {target.name}")


def web_preview(movie: Path, target: Path) -> None:
    """Write seekable VP9 and Opus for browsers without an H.264 decoder."""
    import imageio_ffmpeg  # noqa: PLC0415
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(movie),  # noqa: S603
                    "-map", "0:v:0", "-map", "0:a:0", "-vf", "scale=720:-2:flags=lanczos,setsar=1",
                    "-c:v", "libvpx-vp9", "-threads", "3", "-row-mt", "1", "-speed", "4", "-crf", "28",
                    "-b:v", "0", "-g", "60", "-pix_fmt", "yuv420p", "-c:a", "libopus", "-b:a", "80k",
                    "-ar", "48000", "-y", str(target)], check=True, stdin=subprocess.DEVNULL)


def extract_stills(movie: Path, folder: Path) -> None:
    """Read a settled frame from each scene for browsers without a video decoder."""
    import imageio_ffmpeg  # noqa: PLC0415
    vf = f"fps=1/{STEP},scale=640:800:flags=lanczos,setsar=1"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(movie),  # noqa: S603
                    "-map", "0:v:0", "-vf", vf, "-threads", "1", "-q:v", "2",
                    "-y", str(folder / "scene-%02d.jpg")], check=True, stdin=subprocess.DEVNULL)
    if len(list(folder.glob("scene-*.jpg"))) != len(SCRIPT):
        raise ValueError("The Facebook clip and its storyboard have different scene counts")


def _data(file: Path, mime: str) -> str:
    content = file.read_bytes()
    if file.suffix in (".txt", ".srt"):
        # Match the repository's LF checkout even if a Windows editor wrote CRLF.
        content = content.replace(b"\r\n", b"\n")
    return f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"


def _story(previews: Path) -> str:
    """Keep the script legible even if media, images or scripting are blocked."""
    details = (
        "建置空間還差 24 GB", "保留測試環境的 data.vhdx", "Artifacts 兩週多了 27 GB",
        QUERY, "api-142.zip 18 GB、web-142.7z 9 GB",
        "試算比目標多出 3 GB", "移動前再核對一次路徑", "先確認是否需要還原", "FileTree 免費開源",
    )
    scenes = []
    for index, (step, extra) in enumerate(zip(SCRIPT, details, strict=True)):
        at = STEP * index
        image = _data(previews / f"scene-{index + 1:02d}.jpg", "image/jpeg")
        first, second = map(html.escape, step[2:])
        title = html.escape(extra)
        if extra == QUERY:
            title = f'Ctrl + F　<code id="query">{title}</code>'
        scenes.append(
            f'<li data-at="{at}"><img width="640" src="{image}" alt="">'
            f'<div><time datetime="PT{at}S">{at // 60:02d}:{at % 60:02d}</time>'
            f'<strong>{title}</strong><p>{first}<br>{second}</p></div></li>'
        )
    return "\n".join(scenes)


def player(media: Path, previews: Path, posts: Path) -> str:
    """Embed clips, the shared storyboard and all eight original files for offline use."""
    values = {"story": _story(previews), "step": str(STEP)}
    for version in FORMATS:
        stem = media / f"FileTree_{version}_zh-TW"
        post = posts / f"Facebook_{version}_zh-TW.txt"
        values[f"{version}_mp4"] = _data(stem.with_suffix(".mp4"), "video/mp4")
        values[f"{version}_webm"] = _data(previews / f"{version}.webm", "video/webm")
        values[f"{version}_cover"] = _data(stem.with_suffix(".jpg"), "image/jpeg")
        values[f"{version}_srt"] = _data(stem.with_suffix(".srt"), "application/x-subrip")
        values[f"{version}_post"] = _data(post, "text/plain;charset=utf-8")
        values[f"{version}_text"] = html.escape(post.read_text(encoding="utf-8-sig").strip())
    template = Path(__file__).with_name("facebook_player.html").read_text(encoding="utf-8")
    return Template(template).substitute(values)


def print_story(source: Path, target: Path, browser: str) -> None:
    """Print the same nine captions and frames on one offline A4 sheet."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415 - optional for the PDF only
    from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415

    with sync_playwright() as pw:
        engine = pw.chromium.launch(channel=browser, headless=True)
        try:
            page = engine.new_page(offline=True)
            page.goto(source.resolve().as_uri() + "#story")
            page.wait_for_selector("#story[open] li.shown")
            page.emulate_media(media="print")
            if page.locator("#story li:visible").count() != len(SCRIPT):
                raise ValueError("The print layout does not contain the whole storyboard")
            page.evaluate("() => Promise.all(Array.from(document.images, img => img.decode()))")
            page.evaluate("() => document.fonts.ready")
            page.pdf(path=target, format="A4", print_background=True, prefer_css_page_size=True, tagged=True)
        finally:
            engine.close()
    pdf = QPdfDocument()
    try:
        pdf.load(str(target))
        if pdf.pageCount() != 1 or QUERY not in pdf.getAllText(0).text():
            raise ValueError("Check the PDF page count and Traditional Chinese fonts before publishing")
    finally:
        pdf.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--music", type=Path, default=OUTPUT / "FileTree_Feed_zh-TW.mp4")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--player-only", action="store_true")
    parser.add_argument("--story-pdf", choices=("msedge", "chrome", "chromium"), help="Print A4 via Playwright")
    args = parser.parse_args()
    folder = inside_repository(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication([]) if not args.player_only or args.story_pdf else None
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        scratch = Path(tmp)
        media = folder if args.player_only else scratch
        if not args.player_only:
            reel = Reel()
            for version, height in FORMATS.items():
                target = media / f"FileTree_{version}_zh-TW.mp4"
                render(reel, target, args.music, height)
                target.with_suffix(".srt").write_text(subtitles(), encoding="utf-8-sig", newline="\n")
                if not reel.frame(2 * FPS, height).save(str(target.with_suffix(".jpg")), "JPEG", 96):
                    raise RuntimeError("Cover export failed")
        previews = scratch / "previews"
        previews.mkdir()
        extract_stills(media / "FileTree_Feed_zh-TW.mp4", previews)
        for version in FORMATS:
            post = f"Facebook_{version}_zh-TW.txt"
            if not (folder / post).is_file():
                (folder / post).write_bytes((OUTPUT / post).read_bytes())
            web_preview(media / f"FileTree_{version}_zh-TW.mp4", previews / f"{version}.webm")
        (scratch / PLAYER).write_text(player(media, previews, folder), encoding="utf-8", newline="\n")
        if args.story_pdf:
            print_story(scratch / PLAYER, scratch / STORY_PDF, args.story_pdf)
        for item in scratch.iterdir():
            if item.is_file():
                item.replace(folder / item.name)
    if app is not None:
        app.quit()


if __name__ == "__main__":
    main()
