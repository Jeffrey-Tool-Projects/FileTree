"""Portable mode, bounded layout exchange and live toolbar order."""

import json
import os

import pytest
from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QPushButton

from test_gui import window as window  # noqa: PLC0414
from je_file_tree.gui import autostart, portable, settings_file
from je_file_tree.gui.layout_dialog import LayoutDialog


def test_portable_mode(tmp_path):
    program = tmp_path / "FileTree.exe"
    program.touch()
    try:
        settings = portable.configure(str(program))
        settings.setValue("theme", "dark")
        settings.sync()
        assert (tmp_path / "FileTreeData" / "settings.ini").exists()
        assert portable.location(QStandardPaths.CacheLocation) == str(tmp_path / "FileTreeData")
        assert autostart.launch_arguments(is_compiled=True, executable="", program_path=str(program)) == (
            str(program), "--portable", "--background")
        assert portable.configure(str(program)).value("theme") == "dark"
    finally:
        portable.configure(None)
    assert not portable.enabled()


def test_linked_settings_rejected(tmp_path):
    target = tmp_path / "other"
    target.touch()
    data = tmp_path / "FileTreeData"
    data.mkdir()
    os.link(target, data / "settings.ini")
    with pytest.raises(OSError):
        portable.configure(str(target))
    assert not portable.enabled()


def test_layout_save_and_restore(window):
    dialog = LayoutDialog(window)
    dialog.rows.setCurrentRow(1)
    dialog.move(-1)
    dialog.rows.item(1).setCheckState(Qt.Unchecked)
    dialog.names.setEditText("Test")
    dialog.save()
    dialog.accept()
    bar = window.results.quick_actions
    assert window._actions["media_distribution"] not in bar.actions()
    assert window._actions["problem_files"] in bar.actions()
    second = LayoutDialog(window)
    second.fill("")
    second.names.setCurrentText("Test")
    second.load()
    assert second.rows.item(0).data(Qt.UserRole) == "problem_files"
    assert second.rows.item(1).checkState() == Qt.Unchecked
    second.remove()
    second.reject()
    assert "Test" in json.loads(window.settings.value("layout_library"))
    dialog.deleteLater()
    second.deleteLater()


@pytest.mark.parametrize("key,raw", [
    ("navigation/simple", '[["folder",false,true]]'),
    ("home_sections", '[["welcome_recent",true],["welcome_recent",true]]'),
    ("quick_tools", '[["delete",true]]'),
    ("layout_library", '{"x":{"follow_changes":true}}'),
])
def test_invalid_import(key, raw):
    with pytest.raises(ValueError):
        settings_file.loads(settings_file.dumps({key: raw}))


def test_layout_names_and_actions_follow_the_pending_library(window):
    dialog = LayoutDialog(window)
    assert dialog.names.accessibleName() and dialog.names.lineEdit().placeholderText()
    assert dialog.rows.accessibleName()
    assert not any(action.isEnabled() for action in dialog.commands.values())
    dialog.names.setEditText("custom")
    assert dialog.commands["layout_save"].isEnabled()
    assert not dialog.commands["layout_load"].isEnabled()
    dialog.save()
    assert not dialog.commands["layout_save"].isEnabled()
    assert dialog.commands["layout_load"].isEnabled()
    assert dialog.commands["layout_remove"].isEnabled()
    dialog.names.setEditText("second")
    dialog.save()
    dialog.remove()
    assert dialog.names.currentText() == ""
    assert not any(action.isEnabled() for action in dialog.commands.values())
    dialog.reject()
    dialog.deleteLater()


@pytest.mark.parametrize("language", ("en", "zh-TW", "zh-CN", "ja", "ko"))
def test_layout_keyboard_reaches_actions(window, qapp, language):
    window.change_language(language)
    dialog = LayoutDialog(window)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    try:
        for name in ("New", "Saved"):
            dialog.names.setEditText(name)
            if name == "Saved":
                dialog.save()
            qapp.processEvents()
            buttons = [b for b in dialog.findChildren(QPushButton) if b.isEnabled() and b.isVisible()]
            dialog.names.setFocus()
            reached = set()
            for _ in range(40):
                dialog.focusNextChild()
                target = dialog.focusWidget()
                if target in reached:
                    break
                reached.add(target)
            assert dialog.rows in reached
            assert dialog.names in reached or dialog.names.lineEdit() in reached
            assert buttons and all(button in reached for button in buttons)
    finally:
        dialog.reject()
        dialog.deleteLater()
        window.change_language("en")
