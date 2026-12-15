"""Portable mode, bounded layout exchange and live toolbar order."""

import json
import os

import pytest
from PySide6.QtCore import QStandardPaths, Qt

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
