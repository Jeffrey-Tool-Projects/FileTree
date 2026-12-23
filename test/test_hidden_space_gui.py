"""The window that says where a drive's space went: sizes, unknown items, Windows tools and closing early."""

from __future__ import annotations

import threading

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from test_gui import _wait
from test_hidden_space import ledger
from je_file_tree.core.hidden_space import (
    COMPONENT_STORE, FILE_TABLE, NEEDS_RIGHTS, RESTORE_POINTS, SMALL_FILES, HiddenSpace, SpaceItem,
)
from je_file_tree.core.node import Node
from je_file_tree.gui import hidden_space_dialog, i18n
from je_file_tree.gui.capacity_panel import CapacityPanel
from je_file_tree.gui.hidden_space_dialog import HiddenSpaceDialog

MB = 1 << 20
SPACE = HiddenSpace(1000 * MB, 700 * MB,
                    (SpaceItem(RESTORE_POINTS, None, NEEDS_RIGHTS), SpaceItem(FILE_TABLE, 90 * MB),
                     SpaceItem(SMALL_FILES, -20 * MB, count=12345)),
                    (SpaceItem(COMPONENT_STORE, 10 * MB, listed=30 * MB),), unread=7)


@pytest.fixture
def dialog(qapp):
    created = []

    def make(provider) -> HiddenSpaceDialog:
        shown = HiddenSpaceDialog(Node("Q:\\", True), ledger(), "auto", provider=provider)
        shown.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        created.append(shown)
        return shown
    yield make
    for shown in created:
        shown.reject()
        shown.deleteLater()
    i18n.set_language(i18n.DEFAULT_LANGUAGE)


@pytest.mark.parametrize("language", ["en", "zh-TW", "zh-CN", "ja", "ko"])
def test_every_item_shows_its_size_or_that_it_is_unknown(qapp, dialog, language) -> None:
    i18n.set_language(language)
    shown = dialog(lambda *_args, **_kwargs: SPACE)
    _wait(qapp, lambda: shown.space is not None)
    assert shown.sizes[RESTORE_POINTS].text() == i18n.tr("size_unknown")
    assert i18n.tr("action_elevate") in shown.hints[RESTORE_POINTS].text()
    assert shown.sizes[FILE_TABLE].text() == "90.0 MB" and shown.sizes[SMALL_FILES].text() == "−20.0 MB"
    assert "12,345" in shown.hints[SMALL_FILES].text() and "30.0 MB" in shown.hints[COMPONENT_STORE].text()
    assert shown.sizes["rest"].text() == "230.0 MB"
    assert i18n.tr("hidden_rest_unknown") in shown.hints["rest"].text() and "7" in shown.hints["rest"].text()
    assert "300.0 MB" in shown.summary.text()


def test_buttons_open_only_the_fixed_windows_tools(qapp, dialog, monkeypatch) -> None:
    opened, warned = [], []
    monkeypatch.setattr(hidden_space_dialog, "open_system_tool", lambda tool, path: opened.append((tool, path)))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warned.append(args[-1]) or QMessageBox.StandardButton.Ok)
    shown = dialog(lambda *_args, **_kwargs: SPACE)
    _wait(qapp, lambda: shown.space is not None)
    assert set(shown.tools) == {RESTORE_POINTS, COMPONENT_STORE}
    for button in shown.tools.values():
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert opened == [("restore", ""), ("cleanup", "")] and len(warned) == 2


def test_closing_early_cancels_the_reading(qapp, dialog) -> None:
    started = threading.Event()

    def provide(_root, _ledger, *, administrator, cancel):
        started.set()
        cancel.wait(10)
        return SPACE
    shown = dialog(provide)
    _wait(qapp, started.is_set)
    shown.reject()
    _wait(qapp, shown.worker.isFinished)
    assert shown.space is None and shown.worker.cancel.is_set()


def test_the_link_appears_only_for_a_drive_that_can_be_explained(qapp) -> None:
    panel = CapacityPanel()
    asked = []
    panel.explain_requested.connect(lambda: asked.append(True))
    try:
        panel.set_ledger(ledger())
        assert panel.explain.isHidden()
        panel.set_ledger(ledger(), explainable=True)
        assert not panel.explain.isHidden()
        panel.explain.click()
        assert asked == [True]
        panel.set_ledger(None)
        assert panel.isHidden() and panel.explain.isHidden()
    finally:
        panel.close()
