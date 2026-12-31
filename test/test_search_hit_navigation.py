"""Reaching an exact content match in either search view never opts the user into previewing files."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from test_gui import _wait, window as window  # noqa: PLC0414
from je_file_tree.core.formatting import format_count
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CHART_TAB, ResultsView
from je_file_tree.gui.startup_search import SearchLaunch
from je_file_tree.gui.tree_model import NODE_ROLE


def test_preview_tab_order_stays_in_the_results_window(qapp, monkeypatch):
    pairs = []
    set_order = QWidget.setTabOrder

    def capture(before, after):
        pairs.append((before, after))
        set_order(before, after)

    monkeypatch.setattr(QWidget, "setTabOrder", staticmethod(capture))
    results = ResultsView()
    try:
        pane = results.details.preview
        assert any(after is pane.encoding for _, after in pairs)
        assert all(before.window() is after.window() for before, after in pairs)
    finally:
        results.deleteLater()


def _show(window, qapp, folder, mode, *, multiple=False):
    root = folder / "logs"
    root.mkdir()
    (root / "later.log").write_bytes(b"ok\n" * 23000 + b"[link] CACHE MISS\n[link] built again\n")
    (root / "earlier.log").write_bytes(b"one\ntwo\nCACHE MISS\n" if multiple else b"other record\n")
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(1220, 870)
    window.show()
    window.start_search(SearchLaunch(str(root), "*.log", "CACHE MISS"))
    results = window.results
    search = results.search
    _wait(qapp, lambda: results.outcome is not None and not search.busy)
    search.cards.set_mode(mode)
    assert search.location.isHidden()
    search.contents.button.click()
    _wait(qapp, lambda: search.contents.worker is None and search.cards.active.isVisible())
    assert not search.location.isHidden() and not results.details.toggle.isChecked()
    return results, search


def _pick(search, qapp, row=0, *, modifier=Qt.KeyboardModifier.NoModifier):
    view = search.cards.active
    view.setFocus()
    index = view.model().index(row, 0)
    view.scrollTo(index)
    qapp.processEvents()
    point = view.visualRect(index).center()
    assert view.indexAt(point) == index
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, modifier, point)
    qapp.processEvents()
    return index.data(NODE_ROLE)


def _visible(control):
    return control.visibleRegion().contains(control.rect().center())


@pytest.mark.parametrize("mode", [TILES, DETAILS])
@pytest.mark.parametrize("action", ["button", "enter"])
def test_only_match_can_be_opened_without_an_extra_click_and_shows_the_actual_line(
        window, qapp, tmp_path, mode, action):
    results, search = _show(window, qapp, tmp_path, mode)
    (node,) = search.model.rows()
    assert search.location.text() == tr("contents_line_details", line=format_count(23001))
    assert not search.table.selectionModel().hasSelection()
    assert results.selected_node() is not node
    if action == "button":
        search.location.click()
    else:
        assert _pick(search, qapp) is node
        assert results.selected_node() is node
        assert not results.details.toggle.isChecked()
        QTest.keyClick(search.cards.active, Qt.Key.Key_Return)
    pane = results.details.preview
    _wait(qapp, lambda: results.info_pane.isVisible() and _visible(pane.enabled))
    assert not pane.enabled.isChecked() and not pane._timer.isActive() and pane._preview is None
    assert results.details.node is node and window.focusWidget() is pane.enabled
    assert pane.lines.label.text() == tr("preview_first_line", line=format_count(23001))
    QTest.keyClick(pane.enabled, Qt.Key.Key_Space)
    _wait(qapp, lambda: pane._preview is not None and _visible(pane.jump))
    assert pane._excerpt is None
    QTest.mouseClick(pane.jump, Qt.MouseButton.LeftButton)
    _wait(qapp, lambda: pane.lines.shows_first_hit and _visible(pane.text.viewport()))
    marks = pane.text.extraSelections()
    assert marks[0].cursor.selectedText() == "CACHE MISS"
    assert pane.text.viewport().visibleRegion().contains(pane.text.cursorRect().center())
    assert pane._preview.start_line == 22999 and pane.lines._line == 23001


@pytest.mark.parametrize("mode", [TILES, DETAILS])
def test_sort_and_selection_follow_real_hits_and_keep_multiple_rows_for_export(window, qapp, tmp_path, mode):
    results, search = _show(window, qapp, tmp_path, mode, multiple=True)
    assert not search.location.isEnabled()
    search.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    first = _pick(search, qapp)
    assert first.name == "earlier.log" and results.selected_node() is first
    assert search.location.text() == tr("contents_line_details", line=format_count(3))
    other = _pick(search, qapp, 1, modifier=Qt.KeyboardModifier.ControlModifier)
    assert other.name == "later.log" and search.selected_match() is None
    assert set(search.contents.match_locations([first, other])) == {(first.path, 3), (other.path, 23001)}
    assert not search.location.isEnabled() and len(search.table.selectionModel().selectedRows()) == 2
    search.location.click()
    assert not results.details.toggle.isChecked()
    search.cards.set_mode(DETAILS if mode == TILES else TILES)
    _pick(search, qapp, 1)
    assert search.selected_match() is other and results.selected_node() is other
    assert search.location.text() == tr("contents_line_details", line=format_count(23001))
    search.contents.box.setText("other term")
    assert search.location.isHidden() and search.selected_match() is None
    search.location.click()
    assert not results.details.toggle.isChecked()


def test_keyboard_and_return_show_the_new_row_in_the_sorted_table(window, qapp, tmp_path):
    results, search = _show(window, qapp, tmp_path, DETAILS, multiple=True)
    _pick(search, qapp)
    QTest.keyClick(search.table, Qt.Key.Key_Down)
    assert results.selected_node() is search.table.model().index(1, 0).data(NODE_ROLE)
    QTest.keyClick(search.table, Qt.Key.Key_Enter)
    assert results.details.node is results.selected_node() and results.details.toggle.isChecked()
    assert not results.details.preview.enabled.isChecked()


def test_unrelated_selection_and_hidden_results_never_steal_navigation(window, qapp, tmp_path):
    results, search = _show(window, qapp, tmp_path, TILES)
    previous = results.selected_node()
    results.tabs.setCurrentIndex(CHART_TAB)
    search.table.selectRow(0)
    search.location.click()
    assert results.selected_node() is previous and results.tabs.currentIndex() == CHART_TAB
    assert not results.details.toggle.isChecked()
    results.show_search()
    search.contents.all_button.click()
    assert search.location.isHidden()
    _pick(search, qapp)
    assert results.selected_node() is previous
    QTest.keyClick(search.cards.active, Qt.Key.Key_Return)
    assert not results.details.toggle.isChecked()


def test_shorter_search_viewport_keeps_the_focused_line_action_reachable(window, qapp, tmp_path):
    results, search = _show(window, qapp, tmp_path, TILES)
    search.location.setFocus()
    _wait(qapp, lambda: _visible(search.location))
    search.contents.setMinimumHeight(180)  # room for a wrapped row, independent of installed fonts
    results._analysis.setFixedHeight(150)
    _wait(qapp, lambda: results._analysis.verticalScrollBar().value() > 0
          and search.location.visibleRegion().boundingRect().height() == search.location.height())
    assert window.focusWidget() is search.location
    QTest.keyClick(search.location, Qt.Key.Key_Space)
    _wait(qapp, lambda: _visible(results.details.preview.enabled))
    assert not results.details.preview.enabled.isChecked()
