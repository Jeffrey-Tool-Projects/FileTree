"""Very sparse limit files must stay editable without losing their line numbers or spaces."""

import pytest
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QTextCursor

from test_gui import _wait
from test_growth_file_dialog import _load, _save
from test_growth_navigation import _show, _step
from test_saved_changes import scans as scans  # noqa: PLC0414
from test_saved_growth import editor as editor  # noqa: PLC0414
from je_file_tree.gui import growth_editor
from je_file_tree.gui.growth_editor import LimitEditor
from je_file_tree.gui.i18n import tr


def _selected_text(edit):
    edit.selectAll()
    return edit.createMimeDataFromSelection().text()


def test_sparse_file_keeps_original_lines_across_edits_undo_redo_and_save(qapp, editor, tmp_path, monkeypatch):
    text = "\n" * 35_000 + "700\n" + "\n" * 40_000 + "Strasse=1\n" + "\n" * 256 + "查詢📁=0\n"
    original = b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode()
    path = tmp_path / "sparse.txt"
    path.write_bytes(original)
    _show(editor, qapp)
    edit = editor.editor
    edit.setPlainText("2KiB")
    _load(editor, path, qapp, monkeypatch)
    assert edit.blockCount() < 10 and editor.preview.text == text
    assert [rule.line for rule in editor.preview.rules] == [35_001, 75_002, 75_259]
    assert _step(editor)[1] == "1"
    assert _step(editor)[1] == "查詢📁"
    assert _step(editor, back=True)[1] == "1"
    edit.insertPlainText("500")
    _wait(qapp, editor.apply.isEnabled)
    expected = text.replace("Strasse=1", "Strasse=500")
    assert editor.preview.text == expected and _step(editor)[1] == "查詢📁"
    assert _selected_text(edit) == expected
    _save(editor, tmp_path / "new.txt", qapp, monkeypatch)
    assert (tmp_path / "new.txt").read_bytes() == expected.encode()
    edit.undo()
    _wait(qapp, editor.apply.isEnabled)
    assert editor.preview.text == text
    edit.undo()
    _wait(qapp, editor.apply.isEnabled)
    assert editor.preview.text == "2KiB"
    edit.redo()
    _wait(qapp, editor.apply.isEnabled)
    assert editor.preview.text == text and _step(editor)[1] == "1"
    assert path.read_bytes() == original


def test_paste_starts_inside_a_rule_and_error_selection_uses_real_line_number(editor, qapp):
    _show(editor, qapp)
    edit = editor.editor
    edit.setPlainText("2KiB")
    edit.moveCursor(QTextCursor.MoveOperation.End)
    paste = QMimeData()
    paste.setText("\r\n" * 40_000 + "not-a-size")
    edit.insertFromMimeData(paste)
    _wait(qapp, editor.navigation.next_issue.isEnabled)
    assert edit.blockCount() == 3
    assert editor.status.text() == tr("saved_limit_invalid", line=40_001)
    assert _step(editor)[1] == "not-a-size"
    edit.insertPlainText("Strasse=100")
    _wait(qapp, editor.apply.isEnabled)
    assert editor.preview.text == "2KiB" + "\n" * 40_000 + "Strasse=100"


@pytest.mark.parametrize("count", [2, 500, 50_000])
def test_copy_and_reopen_preserve_literal_path_spaces_and_trailing_lines(qapp, count):
    text = "NB\u00a0SP=1\n" + "\n" * count + "專案/📁=0" + "\n" * count
    edit = LimitEditor()
    edit.load(text)
    assert edit.source_block(count + 2).text() == "專案/📁=0"
    assert edit.source() == text and _selected_text(edit) == text
    if count < 1000:
        assert edit.blockCount() == text.count("\n") + 1


def test_pasting_a_similar_label_or_copying_a_folder_name_never_expands_it(qapp):
    edit = LimitEditor()
    edit.load("0" + "\n" * 40_000 + "out=1")
    marker = edit.toPlainText().splitlines()[1]
    assert marker.startswith("…")
    edit.moveCursor(QTextCursor.MoveOperation.End)
    tail = f"\n{marker}=2\n{marker}\n"
    edit.insertPlainText(tail)
    assert edit.source() == "0" + "\n" * 40_000 + "out=1" + tail
    block = edit.source_block(40_002)
    cursor = QTextCursor(block)
    cursor.setPosition(block.position() + len(marker), QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cursor)
    assert edit.createMimeDataFromSelection().text() == marker


def test_expansion_cannot_exceed_the_file_budget(qapp, monkeypatch):
    edit = LimitEditor()
    edit.load("0" + "\n" * 40_000 + "out=1" + "\n" * 40_000)
    monkeypatch.setattr(growth_editor, "MAX_LIMIT_BYTES", 40_000)
    assert edit.source() == "0" + "\n" * 40_000 + "out=1\n" + edit.toPlainText().splitlines()[-1] + "\n"
