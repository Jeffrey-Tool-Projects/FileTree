"""Resizing and scaling preserve reachable home, toolbar and workspace controls."""

from datetime import datetime, timedelta, UTC
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolBar
import pytest

from test_gui import _wait
from test_workspace_gui import workspace as workspace  # noqa: PLC0414 - shared fixture
from je_file_tree.gui import i18n, welcome
from je_file_tree.gui.home_dashboard import Growth
from je_file_tree.gui.text_scale import text_percent
from je_file_tree.gui.text_size import text_size_controller


@pytest.fixture(autouse=True)
def _restore_size(qapp):
    yield
    text_size_controller().apply(100)


def _settle(qapp):
    for _ in range(6):
        qapp.processEvents()


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_home_reflows_without_hiding_path_or_clipping_workspace_actions(workspace, monkeypatch, qapp, language):
    monkeypatch.setattr(welcome, "drives", lambda: [])
    window = workspace.current
    home = window.welcome
    toolbar = window.findChild(QToolBar, "main_toolbar")
    window.change_language(language)
    workspace.show()
    _wait(qapp, lambda: not home._drive_timer.isActive() and home._drive_worker is None)
    home.drive_rows = (welcome.DriveSnapshot("Q:/", "Name" * 60, 1000, 250),)
    home.retranslate()
    home.growth.period.setCurrentIndex(2)
    window.path_edit.setText("Q:/preserve this path")
    drive = home.drive_cards[0]
    for percent, width in ((100, 1100), (150, 800), (200, 640), (100, 640), (100, 1600)):
        text_size_controller().apply(percent)
        workspace.resize(width, 550)
        _settle(qapp)
        assert workspace.width() == width
        assert home.scroll.horizontalScrollBar().maximum() == 0
        for title in (home._title, home._subtitle):
            assert title.isVisible() and title.height() + 1 >= title.heightForWidth(title.width())
        assert home.drive_cards[0] is drive
        assert drive.badge.width() == round(44 * percent / 100)
        assert drive.button.accessibleName().endswith(")") and "Name" * 60 in drive.button.toolTip()
        assert window.path_edit.text() == "Q:/preserve this path"
        assert not workspace.tabs.tabBar().isVisible(), "one tab needs no strip"
        for control in (window.path_edit, window._scan_path, toolbar.widgetForAction(window._actions["help"]),
                        home._choose, home.scan_all, home.customize, home.refresh, home.growth.start_date,
                        home.growth.end_date, workspace.templates_button, workspace.budget_button,
                        workspace.new_button):
            assert control.isVisible() and control.parentWidget().rect().contains(control.geometry()), control
        for button in (workspace.templates_button, workspace.budget_button, workspace.new_button):
            assert button.accessibleName() and button.toolTip()
    assert toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    assert workspace.templates_button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly
    assert workspace.new_button.text() == i18n.tr("workspace_new")


def test_long_warnings_leave_room_for_keyboard_status_actions(workspace, monkeypatch, qapp):
    monkeypatch.setattr(welcome, "drives", lambda: [])
    text_size_controller().apply(200)
    workspace.resize(640, 520)
    workspace.show()
    workspace.budgets.error = "Long folder name " * 50
    # The counts show only while budgets exist; they live in the current tab's status bar, the only one shown.
    monkeypatch.setattr(workspace.budgets, "rows", (SimpleNamespace(status="over"), SimpleNamespace(status="unknown")))
    workspace._budget_status()
    workspace.background._failed("x" * 300)
    _settle(qapp)
    for label in (workspace.budget_label, workspace.background.label):
        assert label.text() == label.toolTip() and label.width() < label.sizeHint().width()
        assert not label.grab().isNull()
    for button in (workspace.budget_over, workspace.budget_unknown):
        assert button.width() >= button.sizeHint().width()
        assert button.accessibleName() and workspace.current.statusBar().rect().contains(button.geometry())
    assert workspace.width() == 640


def test_auto_size_reflows_existing_growth_cards_without_reading_history(workspace, monkeypatch, qapp):
    monkeypatch.setattr(welcome, "drives", lambda: [])
    workspace.resize(1920, 1080)
    workspace.show()
    _wait(qapp, lambda: text_percent() == 150)
    growth = workspace.current.welcome.growth
    now = datetime.now(UTC)
    growth.rows = tuple(Growth(path, now - timedelta(days=1), now, 1024, 512) for path in ("Q:/a", "Q:/b"))
    growth._render()
    _settle(qapp)
    second = growth.grid.itemAt(1).widget()
    assert growth.grid.getItemPosition(1)[:2] == (0, 1)
    workspace.resize(480, 520)
    _wait(qapp, lambda: text_percent() == 90)
    _settle(qapp)
    assert growth.grid.itemAt(1).widget() is second
    assert growth.grid.getItemPosition(1)[:2] == (1, 0)
    workspace.resize(640, 520)
    workspace.current.text_size_menu.choose(200)
    _settle(qapp)
    assert growth.grid.getItemPosition(1)[:2] == (1, 0)
    assert growth.grid.itemAt(1).widget() is second and growth.worker is None
    assert second.height() >= 2 * second.fontMetrics().height()
