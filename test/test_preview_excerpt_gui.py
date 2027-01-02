"""Distant content hits are reread on request and invalidated with their selection."""

from __future__ import annotations

import threading

import pytest
from PySide6.QtCore import Qt

from test_content_line_gui import _locate
from test_gui import _wait, window as window  # noqa: PLC0414
from test_preview import _node, pane as pane  # noqa: PLC0414
from je_file_tree.core.formatting import format_count
from je_file_tree.gui import i18n, preview_pane
from je_file_tree.gui.preview_lines import PreviewQuery


def _show(pane):
    pane.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    pane.resize(270, 430)
    pane.show()


def _open(pane, qapp, tmp_path, *, padding=0, line=30001):
    path = tmp_path / "long.log"
    path.write_bytes(b"ok\r\n" * (line - 1) + b"w" * padding + "第一次警告\r\n再次警告\r\n結束".encode("cp950"))
    _show(pane)
    pane.query_for = lambda _n: PreviewQuery("警告", "cp950", line)
    pane.set_node(_node(path), active=True)
    assert pane.jump.isHidden() and not pane._timer.isActive()
    pane.enabled.setChecked(True)
    _wait(qapp, lambda: pane._preview is not None)
    return path


def _label(line, index, total):
    return i18n.tr("preview_match", line=format_count(line), index=str(index), total=str(total))


def test_real_content_search_jumps_only_after_request_and_uses_the_original_line(
        window, qapp, tmp_path, monkeypatch):
    path = tmp_path / "build.log"
    path.write_bytes(b"ok\r\n" * 30000 + "第一次警告\r\n再次警告\r\n結束".encode("cp950"))
    reads = []
    original = preview_pane.read_match_preview

    def watch(*args, **kwargs):
        reads.append((threading.current_thread(), args[1], args[2], kwargs["encoding"]))
        return original(*args, **kwargs)

    monkeypatch.setattr(preview_pane, "read_match_preview", watch)
    search = _locate(window, qapp, tmp_path)
    (node,) = search.model.rows()
    details = window.results.details
    details.toggle.setChecked(True)
    details.set_node(node)
    pane = details.preview
    assert not reads and pane.jump.isHidden()
    pane.enabled.setChecked(True)
    _wait(qapp, lambda: pane._preview is not None)
    assert pane.jump.text() == i18n.tr("preview_jump") and not pane.jump.isHidden()
    assert pane._preview.start_line == 1 and not reads
    pane.jump.click()
    _wait(qapp, lambda: pane._preview is not None)
    assert pane.text.toPlainText() == "ok\nok\n第一次警告\n再次警告\n結束"
    (mark,) = pane.text.extraSelections()
    assert mark.cursor.selectedText() == "警告"
    assert pane.lines.label.text() == _label(30001, 1, 2)
    assert pane.status.text() == i18n.tr("preview_excerpt")
    assert pane.lines.shows_first_hit and pane.encoding.isHidden()
    pane.lines.previous.click()
    assert pane.lines.label.text() == _label(30002, 2, 2)
    assert pane.jump.text() == i18n.tr("preview_beginning")
    language = i18n.current_language()
    try:
        for lang in i18n.LANGUAGES:
            i18n.set_language(lang)
            pane.retranslate()
            assert pane.jump.text() == i18n.tr("preview_beginning")
            assert pane.lines.label.text() == _label(30002, 2, 2)
            assert pane.jump.toolTip() == i18n.tr("preview_beginning_tip")
    finally:
        i18n.set_language(language)
        pane.retranslate()
    pane.enabled.setChecked(False)
    assert not pane.text.toPlainText() and pane.jump.isHidden() and pane._excerpt is None
    (read,) = reads
    assert read[0] is not threading.current_thread() and read[1:] == ("警告", 30001, "cp950")


@pytest.mark.parametrize(("line", "padding"), [(401, 0), (2, 2005), (22001, 0)])
def test_return_restores_regular_head_and_preserves_the_search_encoding(pane, qapp, tmp_path, line, padding):
    _open(pane, qapp, tmp_path, line=line, padding=padding)
    before = pane._preview
    # On a clipped second line the following hit may already be visible.
    assert not pane.lines.shows_first_hit and pane.jump.isVisible()
    pane.jump.click()
    _wait(qapp, lambda: pane._preview is not None)
    assert pane.lines._line == line and pane.lines.shows_first_hit
    (mark,) = pane.text.extraSelections()
    assert mark.cursor.selectedText() == "警告"
    pane.jump.click()
    _wait(qapp, lambda: pane._preview is not None)
    assert pane._preview == before and pane._excerpt is None and pane.jump.isVisible()
    assert pane.encoding.isVisible() and pane.encoding.currentData() == "cp950"


def test_no_extra_action_when_first_match_is_already_highlighted(pane, qapp, tmp_path):
    _open(pane, qapp, tmp_path, line=4)
    assert pane.lines.shows_first_hit and pane.jump.isHidden()
    pane.lines.next.click()
    pane.retranslate()
    assert pane.lines._line == 5 and pane.jump.isHidden() and pane._excerpt is None


@pytest.mark.parametrize("action", ["changed", "cleared", "unchanged", "disabled", "stopped", "replaced"])
def test_return_to_hidden_tab_only_restores_a_needed_head(pane, qapp, tmp_path, monkeypatch, action):
    path = _open(pane, qapp, tmp_path)
    pane.jump.click()
    _wait(qapp, lambda: pane._preview is not None)
    assert "再次警告" in pane.text.toPlainText()
    pane.hide()
    reads = []
    original = preview_pane.read_preview

    def record(*args, **kwargs):
        reads.append(kwargs["encoding"])
        return original(*args, **kwargs)

    monkeypatch.setattr(preview_pane, "read_preview", record)
    if action != "unchanged":
        pane.query_for = None
        pane.refresh_search()
        assert not pane.text.toPlainText() and not pane.text.extraSelections()
    if action == "changed":
        pane.query_for = lambda _n: PreviewQuery("ok", "auto", 1)
        pane.refresh_search()
    elif action == "disabled":
        pane.enabled.setChecked(False)
    elif action == "stopped":
        pane.stop(wait=True)
    elif action == "replaced":
        path.write_bytes(b"new file")
    else:
        pane.refresh_search()
    assert not pane._timer.isActive() and pane._current is None and not reads
    pane.show()
    if action in {"unchanged", "disabled", "stopped"}:
        assert not pane._timer.isActive() and not reads
        assert ("再次警告" in pane.text.toPlainText()) == (action == "unchanged")
        return
    assert pane._timer.isActive()
    _wait(qapp, lambda: not pane._timer.isActive() and not pane._running)
    assert reads == ["utf-8"]
    if action == "replaced":
        assert pane.status.text() == i18n.tr("preview_failed")
        assert not pane.text.toPlainText()
    else:
        assert pane.text.toPlainText().startswith("ok\n")
        assert pane.lines.shows_first_hit == (action == "changed")
    pane.hide()
    pane.show()
    assert not pane._timer.isActive() and reads == ["utf-8"]


def test_replaced_file_cannot_expose_a_stale_excerpt(pane, qapp, tmp_path):
    path = _open(pane, qapp, tmp_path)
    path.write_bytes(b"replacement")
    pane.jump.click()
    _wait(qapp, lambda: pane._current is None)
    assert pane.status.text() == i18n.tr("preview_failed")
    assert not pane.text.toPlainText() and not pane.text.extraSelections()


@pytest.mark.parametrize("action", ["back", "edit", "disable", "change", "hidden"])
def test_pending_excerpt_cannot_replace_a_new_preview(pane, qapp, tmp_path, monkeypatch, action):
    _open(pane, qapp, tmp_path)
    entered, release = threading.Event(), threading.Event()
    original = preview_pane.read_match_preview

    def delayed(*args, **kwargs):
        answer = original(*args, **kwargs)
        entered.set()
        release.wait(6)
        return answer

    monkeypatch.setattr(preview_pane, "read_match_preview", delayed)
    pane.jump.click()
    _wait(qapp, entered.is_set)
    worker = pane._current
    try:
        if action == "back":
            pane.jump.click()
        elif action == "disable":
            pane.enabled.setChecked(False)
        elif action == "change":
            other = tmp_path / "other.log"
            other.write_bytes(b"other")
            pane.query_for = None
            pane.set_node(_node(other), active=True)
        else:
            if action == "hidden":
                pane.hide()
            pane.query_for = None
            pane.refresh_search()
        assert worker.cancel.is_set()
    finally:
        release.set()
    _wait(qapp, lambda: not pane._running and not pane._timer.isActive())
    assert pane._excerpt is None and "警告" not in pane.text.toPlainText()
    if action in ("disable", "hidden"):
        assert not pane.text.toPlainText() and pane.jump.isHidden()
    elif action == "change":
        assert pane.text.toPlainText() == "other" and pane.jump.isHidden()
    else:
        assert pane.text.toPlainText().startswith("ok\n")
