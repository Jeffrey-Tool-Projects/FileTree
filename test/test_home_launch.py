"""Home shortcuts must follow the scan they started, including cancellation and replacement."""

import pytest
from PySide6.QtWidgets import QFileDialog, QPushButton

from test_gui import _wait, window as window  # noqa: PLC0414
from je_file_tree.gui.results_view import (
    CHART_TAB, CLEANUP_TAB, DASHBOARD_TAB, DUPLICATES_PAGE, LARGEST_TAB, SUGGESTIONS_PAGE,
)


@pytest.mark.parametrize(("target", "page", "subpage"), [
    ("smart_cleanup", CLEANUP_TAB, SUGGESTIONS_PAGE), ("tab_duplicates", CLEANUP_TAB, DUPLICATES_PAGE),
    ("tab_largest", LARGEST_TAB, None), ("action_media_distribution", DASHBOARD_TAB, None),
])
def test_home_launch(window, qapp, sample_tree, monkeypatch, target, page, subpage):
    media = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(sample_tree))
    monkeypatch.setattr(window, "show_media_distribution", lambda: media.append(window.results.outcome))
    window.welcome.shortcuts[target].click()
    _wait(qapp, lambda: window.results.outcome is not None)
    assert window.results.tabs.currentIndex() == page
    if subpage is not None:
        assert window.results.cleanup_pages.currentIndex() == subpage
    assert media == ([window.results.outcome] if target == "action_media_distribution" else [])


@pytest.mark.parametrize("choice", ["cancel", "replace", "navigate"])
def test_home_target_does_not_leak(window, qapp, sample_tree, monkeypatch, choice):
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: "" if choice == "cancel" else str(sample_tree))
    window.welcome.shortcuts["tab_largest"].click()
    if choice == "navigate":
        window.results.tabs.setCurrentIndex(CHART_TAB)
    else:
        if choice == "cancel":
            assert window._worker is None
        window.start_scan(str(sample_tree))
    _wait(qapp, lambda: window.results.outcome is not None)
    assert window.results.tabs.currentIndex() == (CHART_TAB if choice == "navigate" else DASHBOARD_TAB)


def test_pins_are_separate_from_recent_scans(window, sample_tree, monkeypatch):
    page = window.welcome
    path = str(sample_tree)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: path)
    page.pin.click()
    page.pin.click()
    page.set_recent([])
    page.retranslate()
    assert page._pinned.count() == 1 and window._worker is None
    requested = []
    page.scan_requested.disconnect()
    page.scan_requested.connect(requested.append)
    scan, unpin = page._pinned.itemAt(0).widget().findChildren(QPushButton)
    scan.click()
    assert requested == [path]
    unpin.click()
    page.retranslate()
    assert not page._pinned.count()


def test_first_visit_guidance_and_more_tools_respect_choices(window):
    page = window.welcome
    assert page.guide_text.isHidden(), "the subtitle and the three steps already guide a first visit"
    page.guide.click()
    page.retranslate()
    assert not page.guide_text.isHidden()
    assert window.settings.value("home/guide", False, type=bool)
    page.guide.click()
    page.retranslate()
    assert page.guide_text.isHidden() and not window.settings.value("home/guide", True, type=bool)
    bar = window.results.quick_actions
    tool = window._actions["dev_tools"]
    assert tool in window.more_tools.actions() and tool not in bar.actions()
    window.results.navigation.choose_mode("advanced")
    assert tool in bar.actions() and not window.more_tools.actions()
    window.settings.setValue("quick_tools", '[["dev_tools",true]]')
    window.results.navigation.choose_mode("standard")
    assert tool in bar.actions() and window.more_tools.menuAction() not in bar.actions()


def test_home_keeps_one_refresh_one_tool_menu_and_quiet_bins(window, monkeypatch):
    page = window.welcome
    emitted = []
    page.bin_refresh_requested.connect(lambda: emitted.append(True))
    monkeypatch.setattr(page, "refresh_drives", lambda: None)
    page.bin_refresh.setEnabled(True)
    page.refresh.click()
    assert emitted == [True], "the page's Refresh also reads the Recycle Bin totals"
    assert page.bin_refresh.isHidden() and all(button.isHidden() for button in (page._overview, page._bins,
                                                                                    page.presets))
    page.drive_tools.menu().aboutToShow.emit()
    texts = [action.text() for action in page.drive_tools.menu().actions()]
    assert texts == [page._overview.text(), page._bins.text(), page.presets.text()]
    for _key, (_root, label) in page._bin_labels.items():
        assert label.isHidden(), "an unqueried bin says nothing on its drive card"


def test_hidden_home_buttons_belong_to_the_page(window):
    page = window.welcome
    for button in (page._overview, page._bins, page.presets, page.bin_refresh):
        # A parentless widget is deleted by whichever thread's garbage collection finds it.
        assert button.parent() is page and not button.isWindow()
