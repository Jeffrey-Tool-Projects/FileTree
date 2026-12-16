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
