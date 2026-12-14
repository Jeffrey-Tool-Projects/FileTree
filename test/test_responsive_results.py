"""The active result view keeps its own scroll range without moving navigation off screen."""

import pytest
from PySide6.QtCore import Qt
from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export

from je_file_tree.core.scanner import scan
from je_file_tree.gui.results_view import CONTENTS_TAB, GIT_TAB
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.window_settings import RESULTS_PAGE

pytestmark = pytest.mark.usefixtures("closed_windows_gone")


def _settle(qapp):
    for _ in range(6):
        qapp.processEvents()


@pytest.fixture
def shown(window, sample_tree, qapp):
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.text_size_menu.choose(100)
    window.resize(1320, 800)
    window.results.show_outcome(analyse(scan(sample_tree)))
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.show()
    _settle(qapp)
    yield window
    text_size_controller().apply(100)


def test_side_panes_yield_to_the_active_page_then_return(shown, qapp):
    results = shown.results
    nav = results.navigation
    assert results.tree.isVisible() and results.info_pane.isVisible()
    shown.resize(640, 480)
    _settle(qapp)
    assert nav.compact and nav.tree.isChecked() and not nav.details.isChecked()
    assert results.tree.isVisible() and not results.info_pane.isVisible()
    shown.resize(480, 480)
    _settle(qapp)
    assert not results.tree.isVisible() and not nav.tree.isChecked()
    results.focus_results()
    assert shown.focusWidget() is nav.tree and not results.focused_selection()
    shown.resize(1320, 800)
    _settle(qapp)
    assert results.tree.isVisible() and results.info_pane.isVisible()
    assert results.tabs.currentIndex() == CONTENTS_TAB


def test_explicit_pane_choices_survive_resize_and_font_changes(shown, qapp):
    results = shown.results
    nav = results.navigation
    nav.tree.click()
    shown.resize(640, 480)
    shown.text_size_menu.choose(200)
    _settle(qapp)
    assert not nav.tree.isChecked() and not nav.details.isChecked()
    nav.details.click()
    _settle(qapp)
    assert results.info_pane.isVisible() and not results.tree.isVisible()
    assert shown.pages.currentWidget().horizontalScrollBar().maximum() == 0
    shown.text_size_menu.choose(100)
    shown.resize(1320, 800)
    _settle(qapp)
    assert results.info_pane.isVisible() and not results.tree.isVisible()


@pytest.mark.parametrize("language", ["en", "zh-TW", "zh-CN", "ja", "ko"])
def test_large_text_keeps_navigation_and_all_tab_controls_reachable(shown, qapp, language):
    shown.change_language(language)
    shown.text_size_menu.choose(200)
    shown.resize(640, 480)
    results = shown.results
    nav = results.navigation
    for index in range(results.tabs.count()):
        if not results.tabs.isTabVisible(index):
            continue
        results.tabs.setCurrentIndex(index)
        _settle(qapp)
        assert nav.compact and nav.combo.currentData() == index
        assert all(nav.rect().contains(button.geometry()) for button in (nav.combo, nav.tree, nav.details))
        assert shown.pages.currentWidget().horizontalScrollBar().maximum() == 0
        _wait(qapp, lambda: results.tabs.size().expandedTo(results.tabs.minimumSizeHint()) == results.tabs.size())
        assert results.tabs.width() >= results.tabs.minimumSizeHint().width()
        assert results.tabs.height() >= results.tabs.minimumSizeHint().height()
    results.tabs.setCurrentIndex(GIT_TAB)
    _settle(qapp)
    area = results._analysis
    assert area.viewport().width() + area.horizontalScrollBar().maximum() >= results.tabs.width()


def test_overview_uses_the_scroll_viewport_for_large_values(shown, qapp):
    overview = shown.results.overview
    shown.text_size_menu.choose(200)
    shown.resize(640, 480)
    _settle(qapp)
    shown.results.navigation.details.click()
    _settle(qapp)
    before = [value.text() for value in overview.values]
    assert overview.cards[1].y() > overview.cards[0].y()
    shown.text_size_menu.choose(100)
    shown.resize(1840, 900)
    _settle(qapp)
    shown.results.splitter.setSizes([250, 350, 960])
    _settle(qapp)
    assert overview.cards[1].x() > overview.cards[0].x()
    assert [value.text() for value in overview.values] == before
