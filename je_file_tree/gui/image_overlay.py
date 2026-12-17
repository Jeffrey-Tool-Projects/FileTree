"""Overlay two compared pictures: their pixel difference, or one blended over the other with a slider.

Both pictures come from the comparison's own previews; nothing is read again. The right picture is
scaled to the left one's size first, so a resized copy still lines up. In the difference view identical
pixels are black and every change shows bright; the blend view slides from the left picture (0) to the
right one (100).
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout, QWidget

from je_file_tree.gui.i18n import tr

MODES = ("difference", "blend")
_PREVIEW = QSize(640, 480)


def compose(left: QImage, right: QImage, mode: str, amount: int = 50) -> QImage:
    """``right`` over ``left`` (scaled to its size) as a difference or a blend of ``amount`` percent."""
    if mode not in MODES or left.isNull() or right.isNull():
        return QImage()
    base = left.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    top = right.scaled(base.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    result = QImage(base)
    painter = QPainter(result)
    if mode == "difference":
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    else:
        painter.setOpacity(max(0, min(100, amount)) / 100)
    painter.drawImage(0, 0, top)
    painter.end()
    return result


class OverlayPanel(QWidget):
    """The composed picture with its mode and blend slider; recomposes only when an input changed."""

    def __init__(self, source, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = source  # returns the left and right QPixmaps currently shown
        self._key: tuple | None = None
        self.mode = QComboBox()
        for mode in MODES:
            self.mode.addItem(tr(f"overlay_{mode}"), mode)
        self.mode.setAccessibleName(tr("overlay_mode"))
        self.amount = QSlider(Qt.Orientation.Horizontal)
        self.amount.setRange(0, 100)
        self.amount.setValue(50)
        self.amount.setAccessibleName(tr("overlay_amount"))
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.picture.setMinimumHeight(160)
        self.picture.setAccessibleName(tr("overlay_title"))
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("overlay_title")))
        row.addWidget(self.mode)
        row.addWidget(self.amount, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.picture, 1)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.amount.valueChanged.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setInterval(400)  # previews load in the background; pick up a new one shortly after
        self._timer.timeout.connect(self.refresh)

    def showEvent(self, event) -> None:
        """Qt: follow the previews while visible."""
        super().showEvent(event)
        self._timer.start()
        self.refresh()

    def hideEvent(self, event) -> None:
        """Qt: stop following the previews."""
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        """Compose again when a picture, the mode or the blend amount changed."""
        left, right = self._source()
        mode = self.mode.currentData()
        self.amount.setEnabled(mode == "blend")
        key = (left.cacheKey(), right.cacheKey(), mode, self.amount.value())
        if key == self._key:
            return
        self._key = key
        image = compose(left.toImage(), right.toImage(), mode, self.amount.value())
        if image.isNull():
            self.picture.setPixmap(QPixmap())
            self.picture.setText(tr("overlay_waiting"))
            return
        self.picture.setText("")
        self.picture.setPixmap(QPixmap.fromImage(image).scaled(
            _PREVIEW, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
