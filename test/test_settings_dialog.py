"""The settings window drives the menu actions; the settings file is validated value by value, all or nothing."""

from dataclasses import replace
import json

import pytest
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QFileDialog, QMessageBox

from test_gui import window as window  # noqa: PLC0414 - explicit pytest fixture re-export
from je_file_tree.gui import i18n, settings_dialog, settings_file, updates, window_settings
from je_file_tree.gui.change_watch import ENABLED_KEY as FOLLOW_KEY
from je_file_tree.gui.scan_preferences import ScanDefaults
from je_file_tree.gui.settings_dialog import SettingsDialog, apply_settings
from je_file_tree.gui.text_scale import text_percent
from je_file_tree.gui.themes import theme_controller

pytestmark = pytest.mark.usefixtures("closed_windows_gone")


@pytest.fixture
def dialog(window):
    opened = SettingsDialog(window)
    yield opened
    opened.deleteLater()
    window.text_size_menu.choose(100)
    theme_controller().apply("system")
    window.change_language("en")


def test_boxes_mirror_and_drive_the_menu_actions(window, dialog):
    for key, box in dialog.boxes.items():
        action = window._actions[key]
        assert box.isChecked() == action.isChecked() and box.text() == action.text(), key
    dialog.boxes["gentle"].click()
    assert window._actions["gentle"].isChecked() and window.settings.value("gentle_scan", type=bool)
    dialog.boxes["gentle"].click()
    assert not window._actions["gentle"].isChecked() and not window.settings.value("gentle_scan", type=bool)


def test_appearance_choices_apply_at_once(window, dialog):
    def pick(combo, value):
        index = combo.findData(value)
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
    pick(dialog.theme, "dark")
    pick(dialog.text_size, 125)
    pick(dialog.unit, "MB")
    pick(dialog.language, "zh-TW")
    assert theme_controller().choice == "dark" and text_percent() == 125
    assert window.size_unit == "MB" and i18n.current_language() == "zh-TW"


def test_search_shows_only_matching_rows_and_says_when_none_match(dialog):
    dialog.search.setText("gentle")
    assert not dialog.boxes["gentle"].isHidden() and not dialog.boxes["gentle"].parentWidget().isHidden()
    assert dialog.boxes["hidden"].parentWidget().isHidden()
    assert not dialog.empty.isVisibleTo(dialog)
    dialog.search.setText("english")  # an option of the language list
    assert not dialog.language.parentWidget().isHidden()
    dialog.search.setText("no such setting")
    assert dialog.empty.isVisibleTo(dialog) and all(group.isHidden() for group in dialog.groups)
    dialog.search.clear()
    assert all(not row.isHidden() for row, _box, _words in dialog.rows)


def test_settings_category_and_search_filter_the_same_actions(dialog):
    dialog.category.setCurrentIndex(dialog.category.findData("settings_scanning"))
    assert [group.title() for group in dialog.groups if not group.isHidden()] == ["Scanning"]
    dialog.search.setText("gentle")
    assert not dialog.boxes["gentle"].parentWidget().isHidden()
    dialog.category.setCurrentIndex(dialog.category.findData("settings_appearance"))
    assert dialog.empty.isVisibleTo(dialog)
    dialog.search.clear()
    assert not dialog.preview.isHidden() and not dialog.empty.isVisibleTo(dialog)
    dialog.category.setCurrentIndex(0)
    assert all(not group.isHidden() for group in dialog.groups)


def test_preview_uses_live_theme_unit_and_language(dialog):
    dialog.category.setCurrentIndex(dialog.category.findData("settings_appearance"))
    for combo, value in ((dialog.theme, "dark"), (dialog.unit, "MB"), (dialog.language, "zh-TW")):
        combo.setCurrentIndex(combo.findData(value))
        combo.activated.emit(combo.currentIndex())
    assert i18n.tr("theme_dark") in dialog.preview.tile.caption
    assert "MB" in dialog.preview.tile.caption
    assert i18n.tr("settings_preview") in dialog.preview.accessibleName()
    assert dialog.category.currentText() == i18n.tr("settings_appearance")
    assert dialog.windowTitle() == i18n.tr("settings_title")


def test_buttons_open_the_existing_windows(window, dialog, monkeypatch):
    opened = []
    monkeypatch.setattr(window, "edit_exclusions", lambda: opened.append("exclusions"))
    window._actions["exclusions"].triggered.disconnect()
    window._actions["exclusions"].triggered.connect(lambda: opened.append("exclusions"))
    dialog.buttons["exclusions"].click()
    assert opened == ["exclusions"]


def test_every_portable_key_is_one_the_window_uses():
    used = {window_settings.ASK_ADMIN_KEY, window_settings.AUTO_CPU_KEY, window_settings.MFT_SCAN_KEY,
            window_settings.EXCLUSIONS_KEY, window_settings.SCAN_WORKERS_KEY, updates.ENABLED_KEY, FOLLOW_KEY}
    assert used <= set(settings_file.SETTINGS)
    assert set(settings_dialog._FLAGS) == {key for key, setting in settings_file.SETTINGS.items()
                                           if isinstance(setting.default, bool)} - {"history_enabled"}
    assert all(setting.valid(setting.default) for setting in settings_file.SETTINGS.values())


def test_untouched_settings_export_what_the_window_starts_with(window):
    window.settings.clear()
    window._restore()
    values = settings_file.current(window.settings, "en")
    for key, action in settings_dialog._FLAGS.items():
        assert values[key] == window._actions[action].isChecked(), key


def test_an_export_holds_the_settings_in_use_and_round_trips(window, tmp_path):
    window.set_exclusions(["node_modules", "*.tmp"])
    window.set_workers(3)
    values = settings_file.current(window.settings, "ja")
    path = tmp_path / "settings.json"
    settings_file.write(str(path), values)
    assert settings_file.read(str(path)) == values
    assert values["language"] == "ja" and values["scan_workers"] == 3
    assert values["exclusions"] == ["node_modules", "*.tmp"]
    assert "recent" not in path.read_text(encoding="utf-8") and "geometry" not in path.read_text(encoding="utf-8")
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("values", [
    {"theme": "neon"}, {"text_size": 101}, {"text_size": "100"}, {"text_size": True}, {"gentle_scan": 1},
    {"scan_workers": 0}, {"scan_workers": 10**9}, {"scan_workers": 2.0}, {"exclusions": "x"}, {"exclusions": [""]},
    {"exclusions": ["a\0b"]}, {"exclusions": ["x"] * 1001}, {"recent": ["C:/"]}, {"language": "xx"}, {"unit": None},
])
def test_one_unusable_value_refuses_the_whole_file(values):
    with pytest.raises(ValueError, match="unusable setting"):
        settings_file.loads(json.dumps({"format": settings_file.FORMAT, "values": {"gentle_scan": True, **values}
                                        if "gentle_scan" not in values else values}))


@pytest.mark.parametrize("text", [
    "", "[]", "{}", '{"format": "other", "values": {}}', '{"format": "file-tree-settings/1", "values": []}',
    '{"format": "file-tree-settings/1", "values": {}, "extra": 1}',
    '{"format": "file-tree-settings/1", "values": {"theme": "dark", "theme": "light"}}',
])
def test_other_documents_are_refused(text):
    with pytest.raises(ValueError):
        settings_file.loads(text)


def test_an_oversized_file_is_refused(tmp_path):
    path = tmp_path / "big.json"
    path.write_text(" " * (settings_file.MAX_BYTES + 1), encoding="utf-8")
    with pytest.raises(ValueError, match="too large"):
        settings_file.read(str(path))


def test_portable_limit_counts_utf8_bytes_in_both_directions(tmp_path, monkeypatch):
    values = {"exclusions": ["快取"]}
    text = settings_file.dumps(values)
    monkeypatch.setattr(settings_file, "MAX_BYTES", len(text.encode("utf-8")))
    path = tmp_path / "settings.json"
    settings_file.write(str(path), values)
    assert settings_file.read(str(path)) == values
    monkeypatch.setattr(settings_file, "MAX_BYTES", len(text))
    with pytest.raises(ValueError, match="too large"):
        settings_file.read(str(path))
    with pytest.raises(ValueError, match="too large"):
        settings_file.write(str(path), {"exclusions": ["資料夾"]})
    assert path.read_bytes() == text.encode("utf-8")


def test_portable_settings_follow_the_active_restored_tab(window, dialog, tmp_path, monkeypatch):
    before = dialog._current()
    options = window._scan_options()
    defaults = ScanDefaults(7, ("cache",))
    window.restore_scan_preferences(replace(options, include_hidden=False), defaults)
    active = dialog._current()
    assert active == {**before, "include_hidden": False, "scan_workers": 7, "exclusions": ["cache"]}
    path = tmp_path / "settings.json"
    settings_file.write(str(path), before)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(path), ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *_args: pytest.fail("settings differ"))
    monkeypatch.setattr(QMessageBox, "exec", lambda _box: QMessageBox.StandardButton.Yes)
    dialog._import()
    assert window._scan_options() == options


def test_export_refuses_unimportable_exclusions_without_overwriting(window, dialog, tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    path.write_bytes(b"previous")
    window.set_exclusions(["a" * 4097])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(path), ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    dialog._export()
    assert len(warnings) == 1 and path.read_bytes() == b"previous"


def test_damaged_registry_values_do_not_stop_scan_or_export(window, dialog):
    window.settings.setValue("exclusions", 123)
    window.settings.setValue("scan_workers", "9" * 5000)
    window.settings.setValue("saved_searches", "[" * 5000)
    assert window.exclusions() == []
    assert dialog._current()["scan_workers"] == window_settings.DEFAULT_WORKERS
    assert window_settings.saved_searches(window.settings) == {}


def test_registry_text_is_read_as_the_files_types(window):
    window.settings.setValue("gentle_scan", "true")
    window.settings.setValue("scan_workers", "7")
    window.settings.setValue("text_size", "broken")
    window.settings.setValue("exclusions", "only-one")
    values = settings_file.current(window.settings, "en")
    assert values["gentle_scan"] is True and values["scan_workers"] == 7
    assert values["text_size"] == 100 and values["exclusions"] == ["only-one"]


def test_import_asks_first_and_changes_only_what_differs(window, dialog, tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    current = dialog._current()
    settings_file.write(str(path), {**current, "gentle_scan": not current["gentle_scan"], "unit": "GB"})
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args, **_kwargs: (str(path), ""))
    asked = []

    def answer(box):
        asked.append((box.text(), box.defaultButton() is box.button(QMessageBox.StandardButton.No)))
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "exec", answer)
    dialog._import()
    assert asked == [("Change 2 settings to the values in this file?", True)]
    assert window._actions["gentle"].isChecked() == current["gentle_scan"] and window.size_unit == current["unit"]
    monkeypatch.setattr(QMessageBox, "exec", lambda _box: QMessageBox.StandardButton.Yes)
    dialog._import()
    assert window._actions["gentle"].isChecked() != current["gentle_scan"] and window.size_unit == "GB"
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: told.append(args[2]))
    dialog._import()
    assert told == [i18n.tr("settings_same")]
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: told.append(args[2]))
    dialog._import()
    assert told[-1] == i18n.tr("settings_invalid")


def test_applied_settings_reach_the_window_and_are_remembered(window, dialog):
    apply_settings(window, {"include_hidden": False, "exclusions": ["cache"], "scan_workers": 2, "theme": "light",
                            "text_size": 110, "language": "ko"})
    assert not window._actions["hidden"].isChecked() and window.exclusions() == ["cache"]
    assert window._scan_options().workers == 2 and theme_controller().choice == "light" and text_percent() == 110
    assert i18n.current_language() == "ko" and window.settings.value("language") == "ko"


def test_a_preset_loaded_from_the_window_is_shown_and_never_inverted(window, dialog, monkeypatch):
    box, action = dialog.boxes["hidden"], window._actions["hidden"]
    assert box.isChecked() and action.isChecked()

    def load():
        with QSignalBlocker(action):
            action.setChecked(False)

    monkeypatch.setattr(window, "_run_action", lambda key, _run: load() if key == "scan_presets" else None)
    dialog.buttons["scan_presets"].click()
    assert not box.isChecked()
    box.setChecked(True)  # out of step for any other reason: a click still means what it shows
    box.click()
    assert not box.isChecked() and not action.isChecked()
