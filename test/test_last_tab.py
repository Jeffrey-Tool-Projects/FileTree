"""Closing the last tab leaves FileTree open on an empty start page, unless the user chose otherwise."""

from pathlib import Path

from PySide6.QtWidgets import QApplication

from test_gui import _wait
from test_workspace_gui import workspace as workspace  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.core.scanner import scan
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.window_settings import CLOSE_WITH_LAST_TAB_KEY, RESULTS_PAGE, WELCOME_PAGE
from je_file_tree.gui.workspace import _blank


def test_closing_the_last_tab_with_results_opens_an_empty_one(workspace, qapp: QApplication,
                                                               sample_tree: Path) -> None:
    first = workspace.current
    first.results.show_outcome(analyse(scan(sample_tree)))
    first.pages.setCurrentIndex(RESULTS_PAGE)
    first.path_edit.setText(str(sample_tree))
    assert not _blank(first)
    workspace.close_tab(0)
    _wait(qapp, lambda: workspace.tabs.count() == 1 and workspace.current is not first)
    fresh = workspace.current
    assert _blank(fresh) and fresh.pages.currentIndex() == WELCOME_PAGE
    assert not workspace._closing  # the program stays open


def test_closing_an_empty_last_tab_changes_nothing(workspace, qapp: QApplication) -> None:
    only = workspace.current
    assert _blank(only)
    workspace.close_tab(0)
    qapp.processEvents()
    assert workspace.current is only and workspace.tabs.count() == 1
    assert not only._closing and not workspace._closing


def test_the_old_behaviour_is_one_setting_away(workspace, qapp: QApplication) -> None:
    window = workspace.current
    action = window._actions["close_with_last_tab"]
    assert action.isCheckable() and not action.isChecked()  # off by default
    action.trigger()
    assert workspace.settings.value(CLOSE_WITH_LAST_TAB_KEY) in (True, "true")
    workspace.close_tab(0)
    assert workspace._closing  # the whole program closes, as before
    _wait(qapp, lambda: workspace._close_ready)
