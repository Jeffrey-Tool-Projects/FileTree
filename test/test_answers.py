"""Every question before a file operation names its action; only a reversible one is the default."""

from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from je_file_tree.gui import entry_move_prompt
from je_file_tree.gui.i18n import tr

GUI = Path(entry_move_prompt.__file__).parent


@pytest.mark.parametrize(("protected", "default"), [(False, QMessageBox.StandardButton.Yes),
                                                    (True, QMessageBox.StandardButton.No)])
def test_recycle_bin_question_names_its_answers_and_defaults_by_risk(qapp, monkeypatch, protected, default):
    seen = {}

    def answer(box):
        seen["yes"] = box.button(QMessageBox.StandardButton.Yes).text()
        seen["no"] = box.button(QMessageBox.StandardButton.No).text()
        seen["default"] = box.standardButton(box.defaultButton())
        seen["escape"] = box.standardButton(box.escapeButton())
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "exec", answer)
    assert entry_move_prompt.confirm_entry_move(None, "t", "text", protected=protected) == QMessageBox.StandardButton.No
    assert seen == {"yes": tr("action_trash"), "no": tr("answer_cancel"), "default": default,
                    "escape": QMessageBox.StandardButton.No}


def test_every_yes_no_question_goes_through_name_answers():
    plain = [path.name for path in GUI.glob("*.py")
             if "StandardButton.Yes | QMessageBox.StandardButton.No" in (text := path.read_text(encoding="utf-8"))
             and "name_answers(" not in text]
    assert plain == [], "a Yes/No question without action-named answers (UI review, U-20261219-09)"
