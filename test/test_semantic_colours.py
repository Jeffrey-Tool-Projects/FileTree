"""Colours that carry meaning live in one module, and each stays visible on every card."""

import re
from pathlib import Path

import pytest
from PySide6.QtGui import QColor

from je_file_tree.gui import fluent_style, semantic_colours
from je_file_tree.gui.colours import contrast

GUI = Path(__file__).resolve().parents[1] / "je_file_tree" / "gui"
# Modules whose colours are a palette that encodes data or the theme itself, plus this one.
PALETTES = {"semantic_colours.py", "fluent_style.py", "chart_palette.py", "advice_text.py", "age_colours.py",
            "change_colours.py", "treemap_widget.py", "disks_dialog.py", "glyphs.py", "icon.py", "colours.py",
            "themes.py"}
HEX = re.compile(r"[\"']#[0-9a-fA-F]{6}[\"']")


@pytest.mark.parametrize("scheme", ["light", "dark", "contrast"])
def test_every_meaning_keeps_three_to_one_on_the_card(scheme):
    card = QColor(fluent_style._SURFACES[scheme]["card"])
    weak = {name: round(contrast(QColor(value), card), 2) for name, value in semantic_colours.GRAPHICAL.items()
            if contrast(QColor(value), card) < 3}
    assert weak == {}


def test_no_module_hard_codes_a_colour_outside_the_palettes():
    found = {path.name: HEX.findall(path.read_text(encoding="utf-8")) for path in GUI.glob("*.py")
             if path.name not in PALETTES}
    assert {name: hits for name, hits in found.items() if hits} == {}


def test_treemap_keeps_only_its_size_ramp():
    text = (GUI / "treemap_widget.py").read_text(encoding="utf-8")
    ramp = text[text.index("SIZE_BANDS"):text.index(")", text.index("(None"))]
    assert len(HEX.findall(text)) == len(HEX.findall(ramp)), "outlines come from semantic_colours"


def test_every_percentage_goes_through_format_share():
    found = {path.name: re.findall(r":\.\d%\}", path.read_text(encoding="utf-8")) for path in GUI.glob("*.py")}
    assert {name: hits for name, hits in found.items() if hits} == {}, "write shares as format_share does: 42.5 %"
