"""The active result view keeps its own scroll range without moving navigation off screen."""

import pytest
from PySide6.QtCore import Qt
from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export

from je_file_tree.core.scanner import scan
from je_file_tree.gui.app import create_window
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CLEANUP_TAB, CONTENTS_TAB, DUPLICATES_PAGE, GIT_TAB, SUGGESTIONS_PAGE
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
    assert results.tree.isVisible() and not results.info_pane.isVisible()
    results.tabs.setCurrentIndex(CONTENTS_TAB)
    _settle(qapp)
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


def test_pane_preferences_survive_restart_and_restore_independently(shown, qapp):
    nav = shown.results.navigation
    nav.tree.click()
    nav.details.click()
    other = create_window(shown.settings)
    try:
        other.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        other.resize(1320, 800)
        view = other.results
        view.show_outcome(shown.results.outcome)
        other.pages.setCurrentIndex(RESULTS_PAGE)
        other.show()
        _settle(qapp)
        assert view.info_pane.isVisible() and not view.tree.isVisible()
        other.change_language("zh-TW")
        action = view.navigation.tree.actions()[0]
        assert action.text() == tr("pane_auto")
        action.trigger()
        _settle(qapp)
        assert view.tree.isVisible() and view.info_pane.isVisible()
        view.navigation.details.actions()[0].trigger()
        _settle(qapp)
        assert view.tree.isVisible() and not view.info_pane.isVisible()
        assert not shown.settings.contains("panes/tree") and not shown.settings.contains("panes/details")
    finally:
        other.close()
        _wait(qapp, lambda: other._close_ready)
        other.deleteLater()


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
        assert results.quick_actions.widgetForAction(results.smart_cleanup).isVisible()
        assert nav.compact and nav.combo.currentData() == index
        assert all(nav.rect().contains(button.geometry()) for button in (nav.combo, nav.tree, nav.details))
        assert shown.pages.currentWidget().horizontalScrollBar().maximum() == 0
        # The narrow chooser lists an open page the sidebar keeps hidden, so its size may settle a layout later.
        _wait(qapp, lambda: results.tabs.width() >= results.tabs.minimumSizeHint().width()
              and results.tabs.height() >= results.tabs.minimumSizeHint().height())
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


def test_scan_shortcuts_switch_cleanup_pages_and_follow_the_current_scan(window, sample_tree, qapp):
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(1200, 800)
    window.show()
    results = window.results
    bar = results.quick_actions
    assert not bar.isVisible()
    window.start_scan(str(sample_tree))
    assert not bar.isVisible()
    _wait(qapp, lambda: results.outcome is not None and bar.isVisible())
    window.change_language("zh-TW")
    _settle(qapp)
    assert results.smart_cleanup.text() == "智慧清理"
    assert not bar.widgetForAction(results.show_duplicates).isVisible(), "duplicates is a sidebar entry"
    results.show_duplicates.trigger()  # still a command (Ctrl+K): it opens the duplicate sub-page
    assert results.tabs.currentIndex() == CLEANUP_TAB and results.cleanup_pages.currentIndex() == DUPLICATES_PAGE
    button = bar.widgetForAction(results.smart_cleanup)
    assert button.isVisible() and button.isEnabled()
    button.click()
    assert results.tabs.currentIndex() == CLEANUP_TAB
    assert results.cleanup_pages.currentIndex() == SUGGESTIONS_PAGE
    assert bar.widgetForAction(window._reclaim_action).isEnabled()
    assert bar.widgetForAction(window._actions["problem_files"]).isEnabled()
    window.start_scan(str(sample_tree))
    assert not bar.isVisible()
    _wait(qapp, lambda: results.outcome is not None and bar.isVisible())
