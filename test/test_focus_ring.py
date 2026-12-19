"""One keyboard-focus ring, the same width on every kind of control."""

import re

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QApplication, QListView, QStyle, QStyleOptionSlider

from je_file_tree.gui import cards, icon_tile
from je_file_tree.gui.fluent_style import FOCUS, SCROLLBAR, style_sheet, tokens_for

FAMILIES = ("QPushButton:focus", "QToolButton:focus", "QLineEdit:focus", "QComboBox:focus",
            "QCheckBox::indicator:focus")
LISTS = ("QTreeView:focus", "QTableView:focus", "QListView:focus")


@pytest.mark.parametrize("scheme", ["light", "dark", "contrast"])
def test_every_family_draws_the_same_ring(scheme):
    sheet = style_sheet(tokens_for(scheme))
    assert FOCUS == 2
    for family in FAMILIES:
        rules = [body for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet)
                 if family in [part.strip() for part in selectors.split(",")]]
        assert rules, f"{family} has no focus rule"
        assert any(f"{FOCUS}px solid" in body for body in rules), f"{family} draws no {FOCUS} px ring"


def test_lists_mark_focus_without_changing_their_size():
    tokens = tokens_for("light")
    sheet = style_sheet(tokens)
    base = re.search(r"QTreeView, QTableView, QListView, QTextEdit, QTextBrowser \{([^}]*)\}", sheet).group(1)
    focused = re.search(r"QTreeView:focus[^{]*\{([^}]*)\}", sheet).group(1)
    for family in LISTS:
        assert re.search(re.escape(family) + r"[^{]*\{", sheet), family
    # The frame keeps its 1 px width and takes the text colour: no list grows when it takes focus.
    assert "border: 1px" in base and "padding" not in base
    assert f"border-color: {tokens.text}" in focused and "px" not in focused

def test_scroll_bar_handles_are_wide_enough_to_grab(qapp):
    view = QListView()
    view.setStyleSheet(style_sheet(tokens_for("light")))
    model = QStandardItemModel(view)
    for row in range(100):
        model.appendRow(QStandardItem(str(row)))
    view.setModel(model)
    view.resize(200, 100)
    view.show()
    qapp.processEvents()
    bar = view.verticalScrollBar()
    option = QStyleOptionSlider()
    bar.initStyleOption(option)
    slider = bar.style().subControlRect(QStyle.ComplexControl.CC_ScrollBar, option,
                                        QStyle.SubControl.SC_ScrollBarSlider, bar)
    try:
        assert bar.width() == SCROLLBAR == 12 and slider.width() - 2 >= 10, "a 10 px handle in a 12 px bar"
    finally:
        view.deleteLater()


def test_icon_tiles_and_list_cards_share_one_painter(qapp, monkeypatch):
    states = []
    monkeypatch.setattr(icon_tile, "paint_card", lambda _painter, _rect, _palette, state: states.append(state))
    tile = icon_tile.IconTile("folder", "#b8860b", "Title", "Caption")
    tile.resize(240, 64)
    try:
        tile.grab()
        monkeypatch.setattr(tile, "hasFocus", lambda: True)  # offscreen windows never take real focus
        tile.grab()
    finally:
        tile.deleteLater()
    assert len(states) == 2
    assert not states[0] & QStyle.StateFlag.State_HasFocus and states[1] & QStyle.StateFlag.State_HasFocus


@pytest.mark.parametrize("contrast", [False, True])
def test_badges_give_way_to_system_colours_under_high_contrast(qapp, monkeypatch, contrast):
    inks = []
    real_icon = cards.icon
    monkeypatch.setattr(cards, "high_contrast", lambda: contrast)
    monkeypatch.setattr(cards, "icon", lambda name, ink, muted: inks.append(QColor(ink).name()) or real_icon(
        name, ink, muted))
    image = QImage(64, 64, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    cards.paint_badge(painter, QRect(0, 0, 64, 64), "folder", QColor("#b8860b"))
    painter.end()
    text = QApplication.palette().color(QPalette.ColorRole.WindowText).name()
    assert inks == [text if contrast else "#b8860b"]
