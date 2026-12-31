"""Draws the frames of the introduction video: the window, a camera, a cursor and one caption.

Nothing here knows FileTree's pages. ``make_intro_media`` hands in pictures of the window and says where the
camera and the cursor go; every frame goes to ``ffmpeg`` as soon as it is drawn.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
import subprocess

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPolygonF, QRegion

W, H, FPS = 1920, 1080, 30
BACK = QColor("#101d30")
DEEP = QColor("#091221")
INK, SOFT = QColor("#f5f7f9"), QColor("#d5e5f4")
STAGE = 930  # height of the part the window is shown in; the caption stands below it
_CAPTION_X, _HEADLINE_Y, _DETAIL_Y = 211, 994, 1041
_MARKS_H = 8
_FADE = 7  # frames of a change of picture
_DISSOLVE = 12  # frames in which the title gives way to the window, and the window to the end
FAMILIES = {"en": "Segoe UI", "zh-TW": "Microsoft JhengHei UI", "zh-CN": "Microsoft YaHei UI", "ja": "Yu Gothic UI",
            "ko": "Malgun Gothic"}


def ease(t: float) -> float:
    """Slow start and slow end."""
    return 4 * t ** 3 if t < 1 / 2 else 1 - (-2 * t + 2) ** 3 / 2


def font(language: str, pixels: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """The caption typeface of ``language``, with the other scripts of a mixed line behind it."""
    made = QFont()
    made.setFamilies([FAMILIES[language], *(name for name in FAMILIES.values() if name != FAMILIES[language])])
    made.setPixelSize(pixels)
    made.setWeight(weight)
    return made


@dataclass(frozen=True, slots=True)
class View:
    """The camera: the window point in the middle of the stage, and canvas pixels per window unit."""

    x: float
    y: float
    scale: float

    def to(self, other: View, t: float) -> View:
        """The camera ``t`` of the way to ``other``."""
        return View(self.x + (other.x - self.x) * t, self.y + (other.y - self.y) * t,
                    self.scale * (other.scale / self.scale) ** t)

    def on_canvas(self, point: QPointF) -> QPointF:
        """Where a window point lands in the frame."""
        return QPointF((point.x() - self.x) * self.scale + W / 2, (point.y() - self.y) * self.scale + STAGE / 2 + 6)


class Encoder:
    """An ``ffmpeg`` process that takes raw frames."""

    def __init__(self, program: str, target: Path) -> None:
        self.frames = 0
        self._process = subprocess.Popen(  # noqa: S603 - a fixed program without a shell
            [program, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "faster", "-crf", "27",
             "-tune", "animation", "-g", "180", "-threads", "3",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)],
            stdin=subprocess.PIPE)

    def add(self, frame: QImage) -> None:
        """Encode one frame."""
        self._process.stdin.write(frame.constBits())
        self.frames += 1

    def close(self) -> None:
        """Finish the file; a failed encoder is an error, not a short video."""
        self._process.stdin.close()
        if self._process.wait() != 0:
            raise RuntimeError("ffmpeg could not write the video")


class Film:
    """Frames in order: each call below adds the time it takes to the end of the film."""

    def __init__(self, encoder: Encoder, language: str, size: tuple[int, int], colours: Sequence[str]) -> None:
        self._encoder = encoder
        self.language = language
        self.width, self.height = size  # of a scene in window units
        self.rest = View(self.width / 2, self.height / 2, 880 / self.height)
        self.view, self.cursor = self.rest, QPointF(self.width / 2, self.height * .75)
        self.colours = [QColor(colour) for colour in colours]
        self.chapters: list[tuple[str, int]] = []  # name and first frame, for the preview
        self._chapter = -1
        self._text, self._old_text = ("", ""), ("", "")
        self._text_age = 99
        self._scene = self._old = QImage()
        self._still: tuple[tuple, QImage] | None = None
        self._last_view: View | None = None
        self._last_frame, self._ghost, self._ghost_age = QImage(), QImage(), _DISSOLVE

    @property
    def frames(self) -> int:
        """Frames made so far."""
        return self._encoder.frames

    def chapter(self, name: str, text: tuple[str, str]) -> None:
        """Start a chapter: its caption fades in with the next frames."""
        self._chapter += 1
        self.chapters.append((name, self.frames))
        self._old_text, self._text, self._text_age = self._text, text, 0

    def show(self, scene: QImage, *, fade: bool = True) -> None:
        """Change the picture of the window, softly unless it is one step of a running change."""
        previous, self._scene = self._scene, scene
        if fade and not previous.isNull():
            self._old = previous
            for step in range(1, _FADE + 1):
                self._frame(blend=step / (_FADE + 1))
            self._old = QImage()

    def dissolve(self) -> None:
        """Let what is on screen fade out over whatever comes next."""
        self._ghost, self._ghost_age = self._last_frame, 0

    def _send(self, frame: QImage) -> None:
        if self._ghost_age < _DISSOLVE:
            self._ghost_age += 1
            painter = QPainter(frame)
            painter.setOpacity(1 - self._ghost_age / (_DISSOLVE + 1))
            painter.drawImage(0, 0, self._ghost)
            painter.end()
        self._last_frame = frame
        self._encoder.add(frame)

    def hold(self, seconds: float) -> None:
        """Let the viewer look."""
        for _ in range(round(seconds * FPS)):
            self._frame()

    def go(self, *, cursor: QPointF | None = None, view: View | None = None, seconds: float = .8) -> None:
        """Move the cursor and the camera together."""
        start_view, start_cursor = self.view, self.cursor
        view, cursor = view or start_view, cursor or start_cursor
        count = max(1, round(seconds * FPS))
        for number in range(1, count + 1):
            t = ease(number / count)
            self.view = start_view.to(view, t)
            self.cursor = start_cursor + (cursor - start_cursor) * t
            self._frame()
        self.view, self.cursor = view, cursor

    def click(self) -> None:
        """A ring around the cursor."""
        for number in range(1, 9):
            self._frame(ring=number / 9)

    def closer(self, area: QRect, scale: float) -> View:
        """A camera on ``area`` that shows no more emptiness than needed."""
        def clamp(middle: float, room: float, length: float, inset: float) -> float:
            half = room / scale / 2 - inset
            return length / 2 if half * 2 >= length else min(max(middle, half), length - half)

        centre = QRectF(area).center()
        return View(clamp(centre.x(), W, self.width, 16), clamp(centre.y(), STAGE, self.height, 10), scale)

    # --- drawing ------------------------------------------------------------

    def _window(self, view: View, scene: QImage, *, still: bool) -> QImage:
        """The stage with the window in it; the last one that stood still is kept."""
        key = (view, scene.cacheKey())
        if self._still is not None and self._still[0] == key:
            return self._still[1]
        frame = QImage(W, H, QImage.Format.Format_RGB32)
        frame.fill(BACK)
        painter = QPainter(frame)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setClipRect(0, 0, W, STAGE + 14)
        corner = view.on_canvas(QPointF(0, 0))
        area = QRectF(corner.x(), corner.y(), self.width * view.scale, self.height * view.scale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 7))
        # Only around the window: filling what it covers anyway took most of a moving frame's time.
        painter.setClipRegion(QRegion(0, 0, W, STAGE + 14) - QRegion(area.toRect().adjusted(9, 9, -9, -9)))
        for spread in range(26, 0, -2):
            painter.drawRoundedRect(area.adjusted(-spread, -spread + 8, spread, spread + 8), 9 + spread, 9 + spread)
        painter.setClipRect(0, 0, W, STAGE + 14)
        if still:  # area averaging: small text stays sharp while the camera rests
            size = area.size().toSize()
            painter.drawImage(area.topLeft(), scene.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                           Qt.TransformationMode.SmoothTransformation))
        else:
            painter.drawImage(area, scene)
        painter.end()
        if still:
            self._still = key, frame
        return frame

    def _frame(self, *, blend: float = 1, ring: float = 0) -> None:
        moving = self._last_view is not None and self.view != self._last_view
        self._last_view = self.view
        if self._old.isNull():
            frame = self._window(self.view, self._scene, still=not moving).copy()
            painter = QPainter(frame)
        else:
            frame = self._window(self.view, self._old, still=False).copy()
            painter = QPainter(frame)
            painter.setOpacity(blend)
            painter.drawImage(0, 0, self._window(self.view, self._scene, still=False))
            painter.setOpacity(1)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._draw_cursor(painter, ring)
        self._draw_caption(painter)
        painter.end()
        self._send(frame)

    def _draw_cursor(self, painter: QPainter, ring: float) -> None:
        at = self.view.on_canvas(self.cursor)
        if ring:
            colour = QColor("#0f6cbd")
            colour.setAlphaF(.75 * (1 - ring))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(colour, 6))
            painter.drawEllipse(at, 12 + 34 * ring, 12 + 34 * ring)
        arrow = QPolygonF([QPointF(x, y) * 1.75 + at for x, y in
                           ((0, 0), (0, 17), (4, 13.4), (6.8, 19.6), (9.6, 18.4), (6.9, 12.4), (12.2, 12.4))])
        painter.setPen(QPen(QColor("#14171b"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QColor("#ffffff"))
        painter.drawPolygon(arrow)

    def _draw_caption(self, painter: QPainter) -> None:
        painter.fillRect(QRectF(0, STAGE + 14, W, H - STAGE - 14), BACK)
        self._text_age += 1
        shown = min(1.0, self._text_age / 9)
        for text, strength in ((self._old_text, max(0.0, 1 - shown * 2)), (self._text, max(0.0, shown * 2 - 1))):
            if text[0] and strength:
                painter.setOpacity(strength)
                draw_line(painter, QPointF(_CAPTION_X, _HEADLINE_Y), text[0],
                          font(self.language, 40, QFont.Weight.DemiBold), INK)
                draw_line(painter, QPointF(_CAPTION_X, _DETAIL_Y), text[1],
                          font(self.language, 32), SOFT, W - 2 * _CAPTION_X)
        painter.setOpacity(1)
        self._draw_marks(painter)

    def _draw_marks(self, painter: QPainter) -> None:
        """One block per chapter along the lower edge, like the strip of folders in the window."""
        width = W / len(self.colours)
        for number, colour in enumerate(self.colours):
            shade = QColor(colour)
            shade.setAlphaF(1 if number <= self._chapter else .22)
            painter.fillRect(QRectF(number * width + 1.5, H - _MARKS_H, width - 3, _MARKS_H), shade)

    def paint(self, seconds: float, draw: Callable[[QPainter, float], None]) -> None:
        """Frames without the window; ``draw`` gets the painter and the seconds since the start."""
        for number in range(round(seconds * FPS)):
            frame = QImage(W, H, QImage.Format.Format_RGB32)
            frame.fill(DEEP)
            painter = QPainter(frame)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw(painter, number / FPS)
            painter.end()
            self._send(frame)


def draw_line(painter: QPainter, at: QPointF, text: str, face: QFont, colour: QColor, width: float = 0) -> None:
    """One line of text with its baseline at ``at``, made smaller when it would pass ``width``."""
    room = width or W - 2 * _CAPTION_X
    measured = QFontMetricsF(face).horizontalAdvance(text)
    if measured > room:
        face = QFont(face)
        face.setPixelSize(int(face.pixelSize() * room / measured))
    painter.setFont(face)
    painter.setPen(colour)
    painter.drawText(at, text)


def scene(window: QImage, title: str, icon: QImage, bar: int, *, over: QImage | None = None, over_title: str = "",
          dark: bool = False) -> QImage:
    """The window with its title bar, and a dialog in front of it; ``bar`` is the title bar's height in pixels."""
    whole = QImage(window.width(), window.height() + bar, QImage.Format.Format_ARGB32_Premultiplied)
    whole.fill(Qt.GlobalColor.transparent)
    painter = QPainter(whole)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _framed(painter, QRect(0, 0, whole.width(), whole.height()), window, title, icon, bar, dark)
    if over is not None:
        painter.setClipping(False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90))
        painter.drawRoundedRect(QRectF(whole.rect()), 16, 16)
        height = over.height() + bar
        area = QRect((whole.width() - over.width()) // 2, max(bar, (whole.height() - height) // 2),
                     over.width(), height)
        for spread in range(40, 0, -4):
            painter.setBrush(QColor(0, 0, 0, 9))
            shade = QRectF(area).adjusted(-spread, -spread + 12, spread, spread + 12)
            painter.drawRoundedRect(shade, 16 + spread, 16 + spread)
        _framed(painter, area, over, over_title, icon, bar, dark)
    painter.end()
    return whole


def _framed(painter: QPainter, area: QRect, content: QImage, title: str, icon: QImage,  # noqa: PLR0913
            bar: int, dark: bool) -> None:
    outline = QPainterPath()
    outline.addRoundedRect(QRectF(area), 16, 16)
    painter.save()
    painter.setClipPath(outline)
    painter.fillRect(area, QColor("#202020" if dark else "#f3f3f3"))
    side = bar * 9 // 16
    left, middle = area.x() + bar * 3 // 8, area.y() + bar // 2
    painter.drawImage(QRect(left, middle - side // 2, side, side), icon)
    painter.setFont(font("en", bar * 3 // 8))
    ink = QColor("#f0f0f0" if dark else "#1b1b1b")
    painter.setPen(ink)
    name = QRect(left + side + bar // 4, area.y(), area.width() // 2, bar)
    painter.drawText(name, Qt.AlignmentFlag.AlignVCenter, title)
    painter.setPen(QPen(ink, 2))
    arm, step = bar // 7, bar * 23 // 16
    right = area.right() - step // 2
    painter.drawLine(right - arm, middle - arm, right + arm, middle + arm)
    painter.drawLine(right - arm, middle + arm, right + arm, middle - arm)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(right - step - arm, middle - arm, 2 * arm, 2 * arm)
    painter.drawLine(right - 2 * step - arm, middle, right - 2 * step + arm, middle)
    painter.drawImage(QRect(area.x(), area.y() + bar, content.width(), content.height()), content)
    painter.restore()
