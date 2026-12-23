"""Capture three independent chart views for the HTML report."""

from __future__ import annotations

import threading
from collections.abc import Sequence

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from je_file_tree.core.node import Node
from je_file_tree.core.report import check_cancel
from je_file_tree.gui.charts import BARS, SUNBURST, TREEMAP, ChartStack
from je_file_tree.gui.i18n import tr


def capture_report_charts(root: Node, source: ChartStack, unit: str, now: float) -> list[tuple[str, QImage]]:
    """GUI thread: grab whole-root Treemap, Bars and Sunburst without changing the user's views."""
    charts = ChartStack()
    charts.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    charts.resize(1000, 600)
    charts.set_unit(unit)
    charts.set_colour_mode(source.treemap.colour_mode)
    charts.set_age_reference(now)
    charts.treemap.change_colours = charts.sunburst.change_colours = source.treemap.change_colours
    charts.treemap.set_levels(source.treemap.levels)
    charts.set_view_root(root)
    charts.show()
    try:
        captured = []
        for mode in (TREEMAP, BARS, SUNBURST):
            charts.set_mode(mode)
            captured.append((tr("chart_" + mode), charts.currentWidget().grab().toImage()))
        return captured
    finally:
        charts.close()
        charts.deleteLater()


def encode_charts(charts: Sequence[tuple[str, QImage]], cancel: threading.Event) -> list[tuple[str, bytes]]:
    """Worker thread: encode owned chart images, observing cancellation between images."""
    encoded = []
    for title, image in charts:
        check_cancel(cancel)
        data = QByteArray()
        buffer = QBuffer(data)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "PNG"):
            raise OSError("Report PNG encoding failed")
        buffer.close()
        encoded.append((title, bytes(data)))
    return encoded
