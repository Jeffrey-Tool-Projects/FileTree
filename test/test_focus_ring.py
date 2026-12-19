"""One keyboard-focus ring, the same width on every kind of control."""

import re

import pytest

from je_file_tree.gui.fluent_style import FOCUS, style_sheet, tokens_for

FAMILIES = ("QPushButton:focus", "QToolButton:focus", "QLineEdit:focus", "QComboBox:focus",
            "QCheckBox::indicator:focus", "QTreeView:focus", "QTableView:focus", "QListView:focus")


@pytest.mark.parametrize("scheme", ["light", "dark", "contrast"])
def test_every_family_draws_the_same_ring(scheme):
    sheet = style_sheet(tokens_for(scheme))
    assert FOCUS == 2
    for family in FAMILIES:
        rules = [body for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet)
                 if family in [part.strip() for part in selectors.split(",")]]
        assert rules, f"{family} has no focus rule"
        assert any(f"{FOCUS}px solid" in body for body in rules), f"{family} draws no {FOCUS} px ring"


def test_lists_keep_their_content_still_when_the_ring_appears():
    sheet = style_sheet(tokens_for("light"))
    base = re.search(r"QTreeView, QTableView, QListView, QTextEdit, QTextBrowser \{([^}]*)\}", sheet).group(1)
    focused = re.search(r"QTreeView:focus[^{]*\{([^}]*)\}", sheet).group(1)
    # 1 px border + 1 px padding outside, 2 px border + 0 padding with focus: the rows do not move.
    assert "border: 1px" in base and f"padding: {FOCUS - 1}px" in base
    assert f"border: {FOCUS}px" in focused and "padding: 0" in focused
