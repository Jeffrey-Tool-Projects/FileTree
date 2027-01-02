"""Line navigation stays inside the visible preview and uses UTF-16 positions from the original text."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPlainTextEdit

from test_gui import _wait
from test_preview import _node, pane as pane  # noqa: PLC0414 - shared settings and thread cleanup
from je_file_tree.core import preview
from je_file_tree.gui import i18n, preview_pane
from je_file_tree.gui.preview_lines import PreviewLines, PreviewQuery


@pytest.fixture
def browser(qapp):
    editor = QPlainTextEdit()
    editor.setReadOnly(True)
    lines = PreviewLines(editor)
    yield lines
    lines.deleteLater()
    editor.deleteLater()


def _highlight(editor):
    marks = editor.extraSelections()
    assert len(marks) == 1
    return marks[0].cursor.selectedText().replace("\u2029", "\n")


@pytest.mark.parametrize(("body", "term", "original", "row"), [
    ("start\n😀 🔧 Straße", "STRASSE", "Straße", 2),
    ("🗃️ Kelvin", "k", "K", 1),
    ("a\n🚀🍐xßz", "s", "ß", 2),
    ("😀\nﬃ ß 數據", "fi", "ﬃ", 2),
    ("注意\n🔧 K ➔ Straße ⚠️", "ße ⚠", "ße ⚠", 2),
    ("start\nﬃ ß😀警告", "警告", "警告", 2),
    ("", "empty", "", 0),
    ("abc", "", "", 0),
    ("more\ntext", "NO", "", 0),
    ("<wrong>\n<b>警告</b>", "<b>警", "<b>警", 2),
    ("⚠️ hello\nworld", "hello\r\nworld", "hello\nworld", 1),
    ("🇹🇼 🇯🇵\nKŒİ™", "i\u0307", "İ", 2),
    ("🔧 🔺\n• 🧪 狀態", "🧪", "🧪", 2),
])
def test_selected_text_uses_the_original_characters(browser, body, term, original, row):
    browser.display(body, term)
    assert browser.isHidden() == (not term)
    assert browser.previous.isHidden() and browser.next.isHidden()
    if original:
        assert _highlight(browser.editor) == original
        assert browser.editor.textCursor().blockNumber() + 1 == row
    else:
        assert not browser.editor.extraSelections()
        assert browser.label.text() == (i18n.tr("preview_no_match") if term else "")


def test_one_stop_per_line_wraps_in_both_directions_and_preserves_the_current_line(browser):
    body = "alpha\nERR err\n\nerror\n😀 ERROR ERROR\nlast"
    browser.display(body, "Err")
    assert not browser.previous.isHidden() and not browser.next.isHidden()
    assert _highlight(browser.editor) == "ERR"
    original = i18n.current_language()
    try:
        for button, position, index in [(browser.next, 4, 2), (browser.next, 5, 3), (browser.next, 2, 1),
                                        (browser.previous, 5, 3), (browser.previous, 4, 2)]:
            button.click()
            for language in i18n.LANGUAGES:
                i18n.set_language(language)
                browser.retranslate()
                browser.display(body, "Err")
                assert browser.label.text() == i18n.tr("preview_match", line=position, index=index, total=3)
                assert browser.previous.accessibleName() == i18n.tr("preview_prev_match")
                assert browser.next.toolTip() == i18n.tr("preview_next_match")
                assert browser.editor.textCursor().blockNumber() + 1 == position
                assert _highlight(browser.editor).lower() == "err"
    finally:
        i18n.set_language(original)
    browser.display(body, "")
    assert browser.isHidden() and not browser.editor.extraSelections()
    assert browser.editor.toPlainText() == body


def test_reading_stops_at_the_preview_limit_even_for_a_match_after_it(pane, qapp, tmp_path, monkeypatch):
    path = tmp_path / "long.log"
    path.write_bytes(b"visible\n" + b"x" * preview.TEXT_BYTES + b"\nneedle")
    node = _node(path)
    calls = []
    real = preview_pane.read_preview

    def read(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(preview_pane, "read_preview", read)
    pane.query_for = lambda _node: PreviewQuery("needle", "auto")
    pane.enabled.setChecked(True)
    pane.set_node(node, active=True)
    _wait(qapp, lambda: pane._preview is not None)
    assert pane._preview.more and pane.lines.label.text() == i18n.tr("preview_no_match")
    assert not pane.text.extraSelections() and pane.lines.next.isHidden()
    pane.query_for = lambda _node: PreviewQuery("visible", "auto")
    pane.refresh_search()
    assert _highlight(pane.text) == "visible" and len(calls) == 1
    pane.enabled.setChecked(False)
    pane.refresh_search()
    assert pane.lines.isHidden() and not pane.lines.label.text()
    assert not pane.text.toPlainText() and not pane.text.extraSelections()
    assert not pane._timer.isActive()


def test_moving_between_matched_lines_scrolls_the_view_without_reading_again(pane, qapp, tmp_path):
    p = tmp_path / "test.log"
    p.write_text("WARN first\n" + "ok\n" * 346 + "LAST WARN", encoding="utf-8")
    pane.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    pane.resize(265, 360)
    pane.show()
    pane.enabled.setChecked(True)
    pane.query_for = lambda _node: PreviewQuery("warn", "auto")
    pane.set_node(_node(p), active=True)
    _wait(qapp, lambda: pane._preview is not None)
    pane.lines.next.click()
    _wait(qapp, lambda: pane.text.verticalScrollBar().value() > 0)
    assert pane.text.textCursor().blockNumber() == 347
    for width, height in ((480, 840), (220, 285), (380, 600), (225, 325)):
        pane.resize(width, height)
        qapp.processEvents()
        _wait(qapp, lambda: pane.text.viewport().rect().intersects(pane.text.cursorRect()))
        assert _highlight(pane.text) == "WARN"
    assert not pane._timer.isActive()
    pane.lines.next.click()
    assert pane.text.verticalScrollBar().value() == 0
    assert pane.text.textCursor().blockNumber() == 0
    assert pane.text.isReadOnly()
    pane.hide()


def test_a_hit_after_a_long_prefix_is_not_cut_off_at_the_right_edge(pane, qapp, tmp_path):
    p = tmp_path / "column.txt"
    p.write_text("x" * 1500 + "ERROR" + "y" * 200, encoding="utf-8")
    pane.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    pane.resize(265, 355)
    pane.show()
    pane.enabled.setChecked(True)
    pane.query_for = lambda _node: PreviewQuery("error", "auto")
    pane.set_node(_node(p), active=True)
    _wait(qapp, lambda: pane._preview is not None)
    for width in (490, 230, 410, 240):
        pane.resize(width, 345)
        qapp.processEvents()
        marks = pane.text.extraSelections()
        position = marks[0].cursor
        assert position.selectedText() == "ERROR"
        _wait(qapp, lambda pos=position: pane.text.viewport().rect().contains(pane.text.cursorRect(pos)))
        assert pane.text.viewport().rect().contains(pane.text.cursorRect())
    pane.hide()


@pytest.mark.parametrize("action", ["switch", "revert", "manual", "stop"])
def test_a_changed_query_does_not_start_a_read_in_a_hidden_preview(pane, qapp, tmp_path, action):
    p = tmp_path / "legacy.txt"
    p.write_bytes("建置警告".encode("cp950"))
    pane.enabled.setChecked(True)
    pane.set_node(_node(p), active=True)
    _wait(qapp, lambda: pane._preview is not None)
    assert pane._preview.kind == preview.BINARY
    if action == "manual":
        pane.encoding.setCurrentIndex(pane.encoding.findData("cp950"))
        _wait(qapp, lambda: pane._preview is not None)
        pane.query_for = lambda _node: PreviewQuery("other", "auto")
    else:
        pane.query_for = lambda _node: PreviewQuery("警告", "cp950")
    pane.refresh_search()
    assert not pane._timer.isActive() and pane._current is None
    if action == "revert":
        pane.query_for = None
        pane.refresh_search()
    elif action == "stop":
        pane.stop(wait=True)
    pane.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    pane.show()
    assert pane._timer.isActive() == (action == "switch")
    if action == "switch":
        _wait(qapp, lambda: pane._preview is not None and pane._preview.kind == preview.TEXT)
        assert _highlight(pane.text) == "警告"
    elif action == "manual":
        assert pane.encoding.currentData() == "cp950" and pane.text.toPlainText() == "建置警告"
    else:
        assert pane._preview.kind == preview.BINARY
    pane.hide()
