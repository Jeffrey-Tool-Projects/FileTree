"""Frames of the feature videos: one filming, written to the full version and the overview at once.

Every scene lasts exactly ``SCENE`` frames, because the website and the documents link to fixed times. A *track* is
one of the two videos: it takes only its own scenes and draws its own caption, counter and progress.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter

from tools.guide_text import SECONDS
from tools.intro_film import BACK, FPS, H, SOFT, STAGE, W, Encoder, Film, draw_line, font

SCENE = SECONDS * FPS
_LEFT, _HEADLINE_Y, _DETAIL_Y = 116, 994, 1045
_SIDE = 390  # width of the chapter and counter at the right
_BAR = 8
_CUT = 9  # frames in which one scene gives way to the next
_EDGE = 10  # frames of the fade at the ends of a chapter


@dataclass(frozen=True, slots=True)
class Caption:
    """The text below the window: headline, one sentence, and at the right the chapter and the counter."""

    headline: str
    line: str
    chapter: str
    counter: str


class Track:
    """One video: its scenes in this part of the film, its captions and its blocks of progress."""

    def __init__(self, encoder: Encoder, language: str, captions: dict[int, Caption],
                 blocks: Sequence[tuple[int, int, QColor]], start: int) -> None:
        self.encoder, self.language = encoder, language
        self.captions = captions  # by scene number; scenes that are missing are not part of this video
        self.blocks = blocks  # first frame, end frame and colour, over the whole video
        self.at = start  # frame of the whole video
        self.end = start + len(captions) * SCENE
        self.start = start
        self._caption = self._old = Caption("", "", "", "")
        self._age = 0
        self._last = QImage()
        self._ghost = QImage()
        self._bare = self._was_bare = False

    def begin(self, number: int) -> None:
        """Start a scene: the picture on screen fades into it."""
        self._old, self._caption, self._age = self._caption, self.captions[number], 0
        self._ghost, self._was_bare = self._last, self._bare

    def add(self, picture: QImage, *, bare: bool) -> None:
        """Write one frame; ``bare`` pictures fill the frame without a caption."""
        self._age += 1
        self.at += 1
        self._bare = bare
        frame = picture.copy()
        painter = QPainter(frame)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not bare:
            self._draw_caption(painter)
        if self._age <= _CUT and not self._ghost.isNull():
            painter.setOpacity(1 - self._age / (_CUT + 1))
            area = QRect(0, 0, W, H if bare or self._was_bare else STAGE + 14)
            painter.drawImage(area, self._ghost, area)
        edge = min(self.at - self.start, self.end - self.at + 1)
        if edge <= _EDGE:
            painter.setOpacity(1 - edge / (_EDGE + 1))
            painter.fillRect(QRect(0, 0, W, H - _BAR), BACK)
        painter.end()
        self._last = frame
        self.encoder.add(frame)

    def _draw_caption(self, painter: QPainter) -> None:
        painter.fillRect(QRectF(0, STAGE + 14, W, H - STAGE - 14), BACK)
        shown = min(1.0, self._age / _CUT)
        for text, strength in ((self._old, max(0.0, 1 - shown * 2)), (self._caption, max(0.0, shown * 2 - 1))):
            if text.headline and strength and not (text is self._old and self._was_bare):
                painter.setOpacity(strength)
                room = W - 2 * _LEFT - _SIDE
                draw_line(painter, QPointF(_LEFT, _HEADLINE_Y), text.headline,
                          font(self.language, 40, QFont.Weight.DemiBold), QColor("#64efd1"), room)
                draw_line(painter, QPointF(_LEFT, _DETAIL_Y), text.line, font(self.language, 33), SOFT, room)
        painter.setOpacity(1)
        for text, y in ((self._caption.chapter, _HEADLINE_Y), (self._caption.counter, _DETAIL_Y)):
            face = font(self.language, 24)
            width = QFontMetricsF(face).horizontalAdvance(text)
            draw_line(painter, QPointF(W - _LEFT - width, y), text, face, SOFT)
        self._draw_progress(painter)

    def _draw_progress(self, painter: QPainter) -> None:
        """One block per part of the video, filled up to now."""
        whole = self.blocks[-1][1]
        for first, last, colour in self.blocks:
            left, right = first / whole * W + 1.5, last / whole * W - 1.5
            dim = QColor(colour)
            dim.setAlphaF(.22)
            painter.fillRect(QRectF(left, H - _BAR, right - left, _BAR), dim)
            if self.at > first:
                reached = min(1.0, (self.at - first) / (last - first))
                painter.fillRect(QRectF(left, H - _BAR, (right - left) * reached, _BAR), colour)


class GuideFilm(Film):
    """The film of the introduction, cut into scenes of one length and sent to every track that wants them."""

    def __init__(self, tracks: Sequence[Track], language: str, size: tuple[int, int]) -> None:
        super().__init__(tracks[0].encoder, language, size, ("#0f6cbd",))
        self.tracks = tracks
        self._made = 0
        self._started = 0
        self._takers: list[Track] = []
        self._bare = False

    @property
    def frames(self) -> int:
        """Frames made so far, whoever took them."""
        return self._made

    def begin(self, number: int) -> None:
        """Start scene ``number`` for the tracks that contain it."""
        self._started = self._made
        self._takers = [track for track in self.tracks if number in track.captions]
        for track in self._takers:
            track.begin(number)

    def left(self) -> float:
        """Seconds until the scene has to end."""
        return (SCENE - (self._made - self._started)) / FPS

    def finish(self, name: str) -> None:
        """Hold the last picture until the scene is over; one that ran too long is an error in the storyboard."""
        rest = SCENE - (self._made - self._started)
        if rest < 0:
            raise RuntimeError(f"The scene {name!r} is {-rest} frames too long")
        self.hold(rest / FPS)

    def illustrate(self, draw: Callable[[QPainter, float], None]) -> None:
        """Keep the chapter and caption on an illustrated example."""
        super().paint(SECONDS, draw)

    def paint(self, seconds: float, draw: Callable[[QPainter, float], None]) -> None:
        self._bare = True
        super().paint(seconds, draw)
        self._bare = False

    def _draw_caption(self, painter: QPainter) -> None:
        """Every track draws its own."""

    def _send(self, frame: QImage) -> None:
        self._made += 1
        for track in self._takers:
            track.add(frame, bare=self._bare)


def with_menu(window: QImage, menu: QImage, at: QPoint) -> QImage:
    """The picture of the window with an open menu drawn at ``at`` (both in pixels)."""
    whole = window.copy()
    painter = QPainter(whole)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    area = QRectF(QPointF(at), menu.size().toSizeF())
    for spread in range(24, 0, -3):
        painter.setBrush(QColor(0, 0, 0, 8))
        painter.drawRoundedRect(area.adjusted(-spread, -spread + 6, spread, spread + 6), 8 + spread, 8 + spread)
    painter.drawImage(at, menu)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QColor(0, 0, 0, 60))
    painter.drawRect(area)
    painter.end()
    return whole
