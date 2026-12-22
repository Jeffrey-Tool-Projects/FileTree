"""Page explanations stay closed until asked for and keep their whole text reachable."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QComboBox, QPushButton, QTableView, QVBoxLayout, QWidget

from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.fold_note import FoldNote
from je_file_tree.gui.icon_tile import IconTile
from je_file_tree.gui.tables import LargestFilesModel


def test_the_explanation_opens_and_closes(qapp):
    note = FoldNote("the whole explanation")
    assert note.label.isHidden() and note.text() == "the whole explanation"
    assert note.toggle.accessibleDescription() == "the whole explanation"
    note.toggle.click()
    assert not note.label.isHidden()
    note.setText("another")
    assert note.text() == "another" and not note.label.isHidden()
    note.toggle.click()
    assert note.label.isHidden()


def test_rows_of_buttons_keep_the_width_of_their_text(qapp):
    buttons = [QPushButton("One"), QPushButton("Two")]
    row = DialogRow(*buttons)
    row.resize(900, row.sizeHint().height())
    row.show()
    qapp.processEvents()
    assert sum(button.width() for button in buttons) < 450
    choice = QComboBox()
    filled = DialogRow(QPushButton("One"), choice, stretch=1)
    filled.resize(900, filled.sizeHint().height())
    filled.show()
    qapp.processEvents()
    assert choice.width() > 700
    row.close()
    filled.close()


def test_a_hint_waits_for_the_model_of_its_view(qapp):
    view = QTableView()
    hint = EmptyHint(view, lambda: "nothing yet")
    assert hint.label.isHidden()
    view.setModel(LargestFilesModel(view))
    hint.refresh()
    assert not hint.label.isHidden() and hint.label.text() == "nothing yet"


@pytest.mark.parametrize("compact", [False, True])
def test_a_card_is_never_squeezed_to_the_height_of_a_text_button(qapp, compact):
    before = qapp.styleSheet()
    qapp.setStyleSheet("QPushButton { min-height: 24px; padding: 5px 14px; border: 1px solid; }")
    try:
        page = QWidget()
        layout = QVBoxLayout(page)
        tiles = [IconTile("folder", "#888888", "Name", "Caption", compact=compact) for _ in range(3)]
        for tile in tiles:
            layout.addWidget(tile)
        page.show()
        page.resize(300, 60)
        qapp.processEvents()
        assert all(tile.height() >= tile.sizeHint().height() for tile in tiles)
        page.close()
    finally:
        qapp.setStyleSheet(before)
