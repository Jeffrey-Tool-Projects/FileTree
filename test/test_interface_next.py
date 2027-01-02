"""Exercise live navigation mappings, dashboard data and layout persistence off screen."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core.capacity import capacity_ledger
from je_file_tree.core.scanner import scan
from je_file_tree.core.compare import SavedScan, SavedFolder
from je_file_tree.gui import main_window
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.help_dialog import HelpDialog
from je_file_tree.gui.navigation_profile import NavigationProfile
from je_file_tree.gui.results_view import (
    CHANGES_TAB, CHART_TAB, CONTENTS_TAB, DASHBOARD_TAB, GIT_TAB, LARGEST_TAB, PROBLEMS_TAB, SEARCH_TAB, TYPES_TAB,
)
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.tree_model import ACCESSED, ADVICE, MODIFIED
from je_file_tree.gui.ui_preferences import _Columns
from je_file_tree.gui.window_settings import RESULTS_PAGE


@pytest.mark.parametrize("invalid", [
    "invalid", "{}", '[["folder",false,true]]', '[["fake",true,false]]',
    '[["folder",0,false]]', '[["folder",true,true]]', '[["folder",false,false],["folder",true,false]]',
])
def test_invalid_navigation_setting(tmp_path, invalid):
    settings = QSettings(str(tmp_path / "profile.ini"), QSettings.IniFormat)
    settings.setValue("navigation/standard", invalid)
    keys = ("folder", "cleanup", "home")
    assert NavigationProfile.read("standard", keys, settings) == NavigationProfile.default("standard", keys)


def test_page_motion_follows_sidebar_setting(window, qapp):
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.show()
    tabs = window.results.tabs
    accent = window.results.navigation._accent
    tabs.setCurrentIndex(CHART_TAB)
    assert accent.isVisible() and accent.testAttribute(Qt.WA_TransparentForMouseEvents)
    _wait(qapp, accent.isHidden)
    tabs.setCurrentIndex(DASHBOARD_TAB)
    assert accent.isVisible()
    window.settings.setValue("navigation_motion", False)
    tabs.setCurrentIndex(CHART_TAB)
    assert accent.isHidden()


def test_navigation_updates_actual_tab_and_keeps_language_independent_choices(window):
    view = window.results
    nav = view.navigation
    nav.apply_profile(nav.profile.toggle_pin("search"))
    assert nav.combo.itemData(0) == SEARCH_TAB
    nav.list.setCurrentRow(0)
    assert view.tabs.currentIndex() == SEARCH_TAB
    nav.apply_profile(nav.profile.move("chart", -1))  # sections: overview, folder, chart… → overview, chart
    assert nav.combo.itemData(2) == CHART_TAB
    nav.combo.setCurrentIndex(2)
    assert view.tabs.currentIndex() == CHART_TAB
    nav.apply_profile(nav.profile.toggle_hidden("problems"))
    assert nav.combo.findData(PROBLEMS_TAB) == -1
    window.change_language("zh-TW")
    nav.list.setCurrentRow(0)
    assert view.tabs.currentIndex() == SEARCH_TAB
    assert nav.list.item(0).text().endswith(tr("tab_search"))
    assert nav.combo.findData(PROBLEMS_TAB) == -1
    assert not nav.profile.toggle_hidden("folder").hidden - nav.profile.hidden
    assert NavigationProfile.read("standard", nav._icon_names, window.settings) == nav.profile
    nav.choose_mode("advanced")
    assert nav.combo.findData(GIT_TAB) >= 0 and nav.combo.findData(PROBLEMS_TAB) >= 0
    assert not view.tree.isColumnHidden(ACCESSED)
    assert window._actions["file_times"] in view.quick_actions.actions()
    nav.choose_mode("simple")
    assert view.tree.isColumnHidden(MODIFIED) and not view.tree.isColumnHidden(ADVICE)
    assert window._actions["file_times"] not in view.quick_actions.actions()
    assert window._actions["media_distribution"] in view.quick_actions.actions()
    nav.choose_mode("standard")
    assert nav.combo.findData(PROBLEMS_TAB) == -1 and nav.combo.itemData(0) == SEARCH_TAB


def test_menu_reshows_hidden_page_and_repeated_popups_do_not_accumulate_submenus(window, qapp):
    nav = window.results.navigation
    menu = window.interface_menu
    for _ in range(3):
        menu.aboutToShow.emit()
        qapp.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert len(menu.findChildren(QMenu, options=Qt.FindDirectChildrenOnly)) == 1
    menu.actions()[0].trigger()
    assert nav.profile.mode == "simple"
    menu.aboutToShow.emit()
    pages = menu.actions()[-1].menu()
    assert isinstance(pages, QMenu)
    git = next(a.menu() for a in pages.actions() if a.text() == tr("tab_git"))
    git.actions()[-1].trigger()
    assert nav.combo.findData(GIT_TAB) >= 0
    pages.actions()[-1].trigger()
    assert nav.combo.findData(GIT_TAB) == -1


def test_dashboard_actions_and_folder_shares_follow_current_result(window, sample_tree):
    view = window.results
    view.show_outcome(analyse(scan(sample_tree)))
    dashboard = view.dashboard
    folder = dashboard.results.outcome.top_folders[0]
    part = next(part for part in dashboard.strip.parts if part.node is folder)
    assert part.share == .25 and "25.0 %" in dashboard.folders[0].text()  # photos: 250 of the root's 1,000 bytes
    assert not dashboard.folders[0].icon().isNull(), "the folder carries the colour of its part of the strip"
    for index, tab in [(0, CONTENTS_TAB), (2, LARGEST_TAB), (3, CONTENTS_TAB)]:
        view.select_node(folder)
        value = dashboard.summary.values[index]
        QTest.mouseClick(value, Qt.LeftButton)
        assert view.tabs.currentIndex() == tab
        if tab == CONTENTS_TAB:
            assert view.selected_node() is view.outcome.result.root
            assert value.toolTip() == tr("tab_contents") and value.toolTip() in value.accessibleDescription()
        view.show_dashboard.trigger()
    view.clear_capacity()
    assert not dashboard.summary.values[1].isEnabled()
    view.begin_scan()
    assert all(button.isHidden() for button in dashboard.folders) and not dashboard.strip.parts
    assert not any(button.isEnabled() for button in dashboard.summary.values)


def test_dashboard_rejects_stale_data_and_offers_recovery(window, qapp, tmp_path):
    view = window.results
    view.navigation.choose_mode("simple")
    empty = analyse(scan(tmp_path))
    view.show_outcome(empty)
    dashboard = view.dashboard
    assert view.tabs.currentIndex() == DASHBOARD_TAB
    assert dashboard.hint.text() == tr("interface_empty")
    assert dashboard.growth.text() == tr("interface_compare")
    ledger = replace(capacity_ledger(empty.result.root), total=100, used=75)
    view.set_capacity(ledger)
    assert dashboard.usage.value() == 75 and not dashboard.usage.isHidden()
    view.clear_capacity()
    assert dashboard.usage.isHidden() and dashboard.disk.text() == tr("interface_unknown")
    view.begin_scan()
    assert dashboard.hint.text() == tr("overview_live_hint")
    folder = tmp_path / "A & B"
    folder.mkdir()
    (folder / "file.txt").write_text("test")
    result = analyse(scan(tmp_path))
    view.show_outcome(result)
    _wait(qapp, lambda: not view.cleanup.busy)
    assert "A & B" in dashboard.folders[0].accessibleName()
    dashboard.folders[0].click()
    assert view.tabs.currentIndex() == CONTENTS_TAB and view.selected_node().name == folder.name
    view.show_dashboard.trigger()
    assert view.tabs.currentIndex() == DASHBOARD_TAB
    result.result.errors.append((str(tmp_path), "unreadable"))
    view._update_texts()
    assert dashboard.hint.text() == tr("interface_retry")
    dashboard.summary.problems.click()
    assert view.current_list() == view.problems_table


def test_dragged_column_order_is_validated_and_persisted(window, qapp, tmp_path):
    window.setAttribute(Qt.WA_DontShowOnScreen)
    view = window.results
    view.show_outcome(analyse(scan(tmp_path)))
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.resize(1500, 800)
    window.show()
    qapp.processEvents()
    header = view.tree.header()
    controls = header.findChild(_Columns)
    assert controls is not None and header.sectionsMovable() and not header.isFirstSectionMovable()
    header.moveSection(header.visualIndex(MODIFIED), 1)
    header.hide()
    qapp.processEvents()
    assert window.settings.value(controls.key + "/order").split(",")[1] == str(MODIFIED)
    view.tree_columns.reset()
    assert header.visualIndex(ADVICE) == 2
    controls._restore()
    assert header.visualIndex(MODIFIED) == 1
    window.settings.setValue(controls.key + "/order", "1,0")
    controls._restore()
    assert header.visualIndex(MODIFIED) == 1 and header.visualIndex(0) == 0
    window.analysis_status.refresh()
    assert window.analysis_status.accessibleName()


def test_overview_uses_only_current_comparison_and_never_targets_tree(window, qapp, tmp_path, monkeypatch):
    folder = tmp_path / "big"
    folder.mkdir()
    (folder / "example").write_bytes(b"data")
    view = window.results
    view.show_outcome(analyse(scan(tmp_path)))
    view.compare_saved(SavedScan(str(tmp_path), "", {"": SavedFolder("", 0)}))
    _wait(qapp, lambda: not view.changes.busy)
    view.show_dashboard.trigger()
    assert "big" in view.dashboard.growth.text()
    assert str(tmp_path) in view.dashboard.growth.text()
    monkeypatch.setattr(view.tree_filter, "selected_nodes", lambda: [object()])
    assert not view.focused_selection()
    view.changes.stop_comparing()
    assert view.dashboard.growth.text() == tr("interface_compare")


def test_multi_selection_offers_rows_and_omits_single_target_commands(window, sample_tree, monkeypatch):
    result = analyse(scan(sample_tree))
    window.results.show_outcome(result)
    captured = []
    monkeypatch.setattr(main_window, "copy_selected", captured.append)

    class RecordingMenu(QMenu):
        def exec(self, *_args):
            actions = {action.text(): action for action in self.actions()}
            assert tr("menu_open_item") not in actions and tr("menu_copy_path") not in actions
            actions[tr("interface_copy_rows")].trigger()

    monkeypatch.setattr(main_window, "QMenu", RecordingMenu)
    window.results.menu_source = window.results.tree
    rows = result.result.root.children[:2]
    try:
        window.show_menu_for(rows[0], rows, QPoint())
    finally:
        window.results.menu_source = None
    assert captured == [window.results.tree]


@pytest.mark.parametrize("mode", ["standard", "simple", "advanced"])
def test_initial_dashboard_respects_hidden_page_and_rescan(window, sample_tree, mode):
    view = window.results
    nav = view.navigation
    nav.choose_mode(mode)
    view.show_outcome(analyse(scan(sample_tree)))
    assert view.tabs.currentIndex() == DASHBOARD_TAB
    nav.apply_profile(nav.profile.toggle_hidden("home"))
    assert view.tabs.currentIndex() == CONTENTS_TAB
    view.begin_scan()
    view.show_outcome(analyse(scan(sample_tree)))
    assert view.tabs.currentIndex() == CONTENTS_TAB
    assert nav.combo.findData(DASHBOARD_TAB) == -1


def test_initial_dashboard_respects_existing_hidden_setting(window, sample_tree):
    view = window.results
    nav = view.navigation
    nav.apply_profile(nav.profile.toggle_hidden("home"))
    view.show_outcome(analyse(scan(sample_tree)))
    assert view.tabs.currentIndex() == CONTENTS_TAB


def test_scan_preserves_explicit_navigation_and_follow_refresh(window, sample_tree):
    view = window.results
    view.begin_scan()
    view.tabs.setCurrentIndex(CHART_TAB)
    view.tabs.setCurrentIndex(CONTENTS_TAB)
    view.show_outcome(analyse(scan(sample_tree)))
    assert view.tabs.currentIndex() == CONTENTS_TAB
    view.begin_scan(keep_cleanup=True)
    view.show_outcome(analyse(scan(sample_tree)))
    assert view.tabs.currentIndex() == CONTENTS_TAB


def test_dialog_restores_maximized_state_without_granting_confirmation(window, qapp):
    first = HelpDialog(window)
    first.setAttribute(Qt.WA_DontShowOnScreen)
    first.open()
    first.showMaximized()
    qapp.processEvents()
    first.reject()
    second = HelpDialog(window)
    second.setAttribute(Qt.WA_DontShowOnScreen)
    second.open()
    try:
        qapp.processEvents()
        assert second.isMaximized() and second.isModal()
        second.showNormal()
        qapp.processEvents()
        assert not second.isMaximized() and second.isVisible()
    finally:
        second.reject()


def test_moving_problems_skips_unavailable_comparison(window):
    nav = window.results.navigation
    assert nav.combo.findData(CHANGES_TAB) == -1  # no saved scan to compare with: not offered
    previous = nav.combo.findData(TYPES_TAB)  # standard: largest, types, (changes), problems
    assert nav.combo.findData(PROBLEMS_TAB) == previous + 1
    menu = QMenu(nav)
    nav._commands(menu, "problems")
    next(action for action in menu.actions() if action.text() == tr("dash_up")).trigger()
    assert nav.combo.findData(PROBLEMS_TAB) == previous
    assert nav.combo.findData(TYPES_TAB) == previous + 1
    assert nav.combo.findData(CHANGES_TAB) == -1
    menu.deleteLater()
