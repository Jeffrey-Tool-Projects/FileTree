"""The limit editor can navigate a large draft without a text search or accidental Apply."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_gui import _wait
from test_growth_file_dialog import _load
from test_live_growth import _edit, panel as panel  # noqa: PLC0414
from test_saved_changes import _click, open_dialog as open_dialog, scans as scans  # noqa: PLC0414
from test_saved_growth import editor as editor  # noqa: PLC0414
from je_file_tree.gui.saved_growth import SavedGrowthDialog


def _selected(dialog):
    cursor = dialog.editor.textCursor()
    assert dialog.editor.hasFocus() and dialog.isVisible() and not dialog.result()
    assert cursor.blockNumber() == dialog.editor.document().findBlock(cursor.selectionStart()).blockNumber()
    return cursor.blockNumber() + 1, cursor.selectedText()


def _step(dialog, *, back=False):
    modifier = Qt.KeyboardModifier.ShiftModifier if back else Qt.KeyboardModifier.NoModifier
    QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_F4, modifier)
    return _selected(dialog)


def _show(dialog, qapp):
    dialog.show()
    dialog.editor.setFocus()
    _wait(qapp, dialog.editor.hasFocus)


def test_forward_and_backward_skip_passes_and_preserve_the_folder_name(editor, qapp):
    _show(editor, qapp)
    editor.editor.setPlainText("700\n\n./Strasse/2026/=2KiB\n  \n中文=圖📁=32K\nold=12\nStrasse=0")
    assert editor.navigation.next_issue.isEnabled()
    assert _step(editor) == (3, "2KiB")
    assert editor.table.currentIndex().row() == 1
    assert _step(editor) == (5, "中文=圖📁")
    assert _step(editor) == (7, "0")
    assert _step(editor) == (3, "2KiB")
    assert _step(editor, back=True) == (7, "0")
    QTest.keyClicks(editor.editor, "1K")
    assert editor.preview.text.endswith("old=12\nStrasse=1K")
    assert _step(editor, back=True) == (5, "中文=圖📁")
    assert not editor.preview.checks[-1].over_by
    editor.editor.setPlainText("600\nStrasse=500")
    assert not editor.navigation.next_issue.isEnabled() and not editor.navigation.previous_issue.isEnabled()


@pytest.mark.parametrize("column", [0, 1, 2, 5])
@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_edits_the_focused_cell_without_closing_the_window(editor, qapp, column, key):
    _show(editor, qapp)
    editor.editor.setPlainText("\nStrasse=2\n\n路徑📁=meta=1GiB")
    editor.table.setFocus()
    editor.table.setCurrentIndex(editor.model.index(1, column))
    QTest.keyClick(editor.table, key)
    assert _selected(editor) == (4, "路徑📁=meta" if column == 0 else "1GiB")
    assert editor.apply.isEnabled()
    assert editor.preview.text.endswith("路徑📁=meta=1GiB")


def test_double_click_edit_also_works_for_passing_folders_and_whole_limit(editor, qapp):
    _show(editor, qapp)
    editor.editor.setPlainText("1GiB\n\nStrasse=500")
    qapp.processEvents()
    for row, column, expected in [(0, 0, (1, "1GiB")), (1, 0, (3, "Strasse")), (1, 2, (3, "500"))]:
        index = editor.model.index(row, column)
        editor.table.scrollTo(index)
        rect = editor.table.visualRect(index)
        assert rect.isValid()
        QTest.mouseClick(editor.table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
        QTest.mouseDClick(editor.table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
        assert _selected(editor) == expected


def test_invalid_draft_has_a_source_line_but_a_rejected_file_leaves_its_location_alone(editor, qapp, monkeypatch,
                                                                                       tmp_path):
    _show(editor, qapp)
    editor.editor.setPlainText("1GiB\n\nStrasse=123\n ./bad=oops")
    assert not editor.apply.isEnabled()
    assert _step(editor) == (4, " ./bad=oops")
    path = tmp_path / "external.txt"
    path.write_bytes(b"invalid")
    _load(editor, path, qapp, monkeypatch)
    editor.editor.setFocus()
    assert _step(editor, back=True) == (4, " ./bad=oops")
    editor.editor.insertPlainText("missing=0")
    assert editor.apply.isEnabled() and _step(editor) == (3, "123")
    assert _step(editor) == (4, "missing")


def test_loaded_file_keeps_numbering_through_swap_and_a_fresh_dialog(qapp, scans, open_dialog, tmp_path, monkeypatch):
    path = tmp_path / "growth.txt"
    path.write_bytes("\ufeff1GiB\r\n\r\nStrasse=1\r\n\r\nmissing=0\r\n".encode())
    d = open_dialog(scans)
    visited = []

    def edit(dialog):
        _show(dialog, qapp)
        if not visited:
            _load(dialog, path, qapp, monkeypatch)
        visited.append(_step(dialog))
        dialog.accept()
        return 1

    monkeypatch.setattr(SavedGrowthDialog, "exec", edit)
    d.limits.click()
    _click(qapp, d, d.swap)
    d.limits.click()
    assert visited == [(3, "1"), (5, "missing")]


def test_latest_live_lookup_can_navigate_a_large_paste_and_then_a_syntax_error(panel, qapp):
    dialog = _edit(panel, qapp)
    text = "dist=0\n" + "\n".join(f"p/{index}=0" for index in range(1700))
    dialog.editor.setPlainText(text)
    assert not dialog.navigation.next_issue.isEnabled()
    _wait(qapp, dialog.apply.isEnabled)
    assert _step(dialog, back=True) == (1701, "p/1699")
    assert _step(dialog) == (1, "0")
    dialog.editor.setPlainText(text + "\n\n./dist=2")
    assert not dialog.navigation.next_issue.isEnabled()
    _wait(qapp, dialog.navigation.next_issue.isEnabled)
    assert not dialog.apply.isEnabled() and _step(dialog) == (1703, "./dist=2")
    dialog.reject()
