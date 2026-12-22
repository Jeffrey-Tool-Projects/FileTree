"""Heat maps and the type ring: correct grids, hover shares, click choices and vector export."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest

from test_change_watch_gui import _source
from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core.heatmaps import growth_grid, modified_heatmap
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui import insight_charts
from je_file_tree.gui.chart_panels import growth_data, modified_data
from je_file_tree.gui.insight_charts import HeatmapWidget, RingChart, Slice
from je_file_tree.gui.results_view import AGE_TAB, TYPES_TAB


def test_modified_heatmap_puts_every_byte_in_one_cell_or_one_outside_total():
    now = datetime(2026, 12, 17, 12, 0).timestamp()  # a Thursday
    root = Node("owned-heat", True, children=[])
    stamps = {"today": now, "monday": now - 3 * 86400, "old": now - 400 * 86400, "future": now + 5 * 86400,
              "unknown": 0.0}
    for size, (name, stamp) in enumerate(stamps.items(), start=1):
        root.children.append(Node(name, False, size=size * 10, modified=stamp, parent=root))
    heat = modified_heatmap(root, now, weeks=4)
    assert heat.sizes[3][3] == 10 and heat.sizes[0][3] == 20, "Thursday and Monday of the last week"
    assert (heat.older, heat.future, heat.unknown) == (30, 40, 50)
    assert sum(map(sum, heat.sizes)) + heat.older + heat.future + heat.unknown == 150
    assert heat.day(0, 3).date() == (datetime(2026, 12, 14)).date()
    with pytest.raises(ValueError):
        modified_heatmap(root, now, weeks=0)


def test_growth_grid_keeps_the_busiest_folders_and_unknown_changes():
    grid = growth_grid(["a", "b", "c"], [("quiet", [10, 10, 11]), ("busy", [0, 100, 50]), ("gap", [5, None, 9])],
                       limit=2)
    assert grid.folders == ("busy", "quiet") and grid.labels == ("b", "c")
    assert grid.changes == ((100, -50), (0, 1))
    gaps = growth_grid(["a", "b", "c"], [("gap", [5, None, 9])])
    assert gaps.changes == ((None, None),)
    assert growth_grid(["only"], [("x", [1])]).folders == ()


def test_heatmap_widget_hover_click_keyboard_and_svg(qapp):
    now = time.time()
    root = Node("owned", True, children=[Node("f", False, size=100, modified=now)])
    root.children[0].parent = root
    widget = HeatmapWidget()
    widget.resize(600, 200)
    widget.set_data(modified_data(modified_heatmap(root, now, weeks=4), "B"))
    chosen = []
    widget.cell_chosen.connect(lambda row, column: chosen.append((row, column)))
    weekday = datetime.fromtimestamp(now).weekday()
    assert "100.0 %" in widget.text(weekday, 3) and "100 B" in widget.text(weekday, 3)
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_Right)
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert chosen == [(0, 1)]
    assert widget.svg().startswith(b"<?xml")
    grid = growth_grid(["a", "b"], [("dir", [1, None])])
    widget.set_data(growth_data(grid, "B"))
    assert widget.colour(None) == widget.palette().mid().color()


def test_ring_chart_hit_tests_slices_clockwise_from_the_top(qapp):
    ring = RingChart()
    ring.resize(200, 200)
    ring.set_slices([Slice("video", "Video", 300, "#d55e00"), Slice("images", "Images", 100, "#5b95c9"),
                     Slice("empty", "Empty", 0, "#000000")], lambda part: part.label)
    assert [part.key for part in ring.slices] == ["video", "images"]
    assert ring.slice_at(QPointF(170, 100)) == 0, "the right side is inside the first 270 degrees"
    assert ring.slice_at(QPointF(100, 170)) == 0 and ring.slice_at(QPointF(60, 50)) == 1
    assert ring.slice_at(QPointF(100, 100)) is None, "the hole has no slice"
    assert ring.text(1).endswith("25.0 % of the total")


def test_pages_show_the_ring_and_heat_map_and_ring_filters_the_types(window, qapp, tmp_path):
    source, root = _source(window, tmp_path)
    picture = source / "photo.jpg"
    picture.write_bytes(b"x" * 10)
    old = (datetime.now() - timedelta(days=2)).timestamp()
    os.utime(picture, (old, old))
    results = window.results
    from je_file_tree.gui.scan_worker import analyse
    results.show_outcome(analyse(scan(source)))
    assert results.type_ring.slices
    key = results.type_ring.slices[0].key
    results.type_ring.slice_chosen.emit(key)
    assert results._types_combo.currentData() == key
    results.tabs.setCurrentIndex(TYPES_TAB)
    results.tabs.setCurrentIndex(AGE_TAB)
    panel = results.modified_map
    panel.compute()  # the test window is never shown, so no show event starts it
    _wait(qapp, lambda: panel.result is not None)
    assert sum(map(sum, panel.result.sizes)) + panel.result.older >= 10
    results.wait_for_lists()
    assert panel._worker is None


def test_choosing_a_heat_map_day_lists_that_days_files(window, qapp, tmp_path):
    source, _root = _source(window, tmp_path)
    day = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=3)
    (source / "that-day.txt").write_bytes(b"x" * 50)
    (source / "other-day.txt").write_bytes(b"y" * 60)
    os.utime(source / "that-day.txt", (day.timestamp(), day.timestamp()))
    other = (day - timedelta(days=1)).timestamp()
    os.utime(source / "other-day.txt", (other, other))
    results = window.results
    from je_file_tree.gui.results_view import LARGEST_TAB
    from je_file_tree.gui.scan_worker import analyse
    results.show_outcome(analyse(scan(source)))
    panel = results.modified_map
    panel.compute()
    _wait(qapp, lambda: panel.result is not None)
    heat = panel.result
    cell = next((row, column) for row in range(7) for column in range(heat.weeks)
                if heat.day(row, column).date() == day.date())
    panel.chart.cell_chosen.emit(*cell)
    assert results.tabs.currentIndex() == LARGEST_TAB
    _wait(qapp, lambda: results.largest_model.rowCount() > 0)
    assert [node.name for node in results.largest_model.rows()] == ["that-day.txt"]
    assert day.strftime("%Y-%m-%d") in results._focus_label.text()


def test_size_colouring_bands_and_legend(window, qapp, tmp_path):
    from je_file_tree.gui.charts import TREEMAP
    from je_file_tree.gui.treemap_widget import BY_SIZE, SIZE_BANDS, size_band, size_colour

    assert [size_band(size) for size in (0, (1 << 20) - 1, 1 << 20, 5 << 30, 50 << 30)] == [0, 0, 1, 4, 5]
    node = Node("big.iso", False, size=50 << 30)
    assert size_colour(node).name() == SIZE_BANDS[-1][1]
    _source(window, tmp_path)
    results = window.results
    results.charts.set_mode(TREEMAP)
    results.charts.set_colour_mode(BY_SIZE)
    items = results._legend_items()
    assert len(items) == len(SIZE_BANDS) and items[0][1].startswith("Under")
    assert not results.charts.treemap.grab().isNull()


def test_empty_charts_say_so_instead_of_staying_blank(qapp, monkeypatch):
    said = []
    monkeypatch.setattr(insight_charts, "_say_empty", lambda _painter, _size, widget: said.append(type(widget)))
    for chart in (RingChart(), HeatmapWidget()):
        image = QImage(200, 120, QImage.Format.Format_ARGB32)
        painter = QPainter(image)
        chart.draw(painter, image.size())
        painter.end()
        chart.deleteLater()
    assert said == [RingChart, HeatmapWidget]
