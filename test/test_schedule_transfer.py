"""Importing schedules edits only an explicit local draft until the settings dialog is accepted."""

from dataclasses import replace
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QWidget

from je_file_tree.core.automation import Automation
from je_file_tree.core.background import MAX_CONFIG_BYTES, MonitorConfig, load_config
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.gui import i18n
from je_file_tree.gui.autostart import Registration
from je_file_tree.gui.background_dialog import BackgroundDialog
from je_file_tree.gui import schedule_transfer as transfer


def _plans(path):
    extra = MonitorConfig(True, name="Video", priority="high", report_template="growth", roots=(str(path / "video"),),
                          automation=Automation("weekly", 59, 4, 7, True, 2048, True, True, 1320, 360,
                                                65, 80, True, True),
                          policy=CleanupPolicy())
    return MonitorConfig(True, 25, 12, (str(path / "中文"),), Automation("monthly", 123, 31),
                         schedules=(extra, replace(extra, name="Dormant", enabled=False, roots=())),
                         remember_notices=True, priority="low", report_template="cleanup")


def test_transfer_roundtrip_is_a_draft_and_does_not_visit_roots(tmp_path, qapp, monkeypatch):
    parent = QWidget()
    original = _plans(tmp_path)
    source = BackgroundDialog(original, parent)
    target = BackgroundDialog(MonitorConfig(), parent)
    path = tmp_path / "schedule.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    seen = []

    def check(preview):
        seen.append(preview.text.toPlainText())
        return QDialog.Accepted if len(seen) > 1 else QDialog.Rejected

    monkeypatch.setattr(transfer.SchedulePreview, "exec", check)
    try:
        source.export_plans.click()
        neutral = replace(original, enabled=False, remember_notices=False)
        assert load_config(path.read_text(encoding="utf-8")) == neutral
        target.growth.setValue(321)
        target.import_plans.click()
        assert target.configuration() == MonitorConfig()
        assert all(value in seen[0] for value in (str(tmp_path / "中文"), str(tmp_path / "video"), "Video",
                                                   "Dormant", "00:59", "22:00", "06:00", "65%", "80%", "2048"))
        target.import_plans.click()
        assert target.configuration() == neutral
        assert target.growth.value() == 321 and not target.startup.isChecked()
        assert target.result() == QDialog.Rejected and not (tmp_path / "video").exists()
        target.enabled.setChecked(True)
        target.remember.setChecked(True)
        target.import_plans.click()
        assert target.configuration() == original
    finally:
        source.reject()
        target.reject()


def test_invalid_import_preserves_form(tmp_path, qapp, monkeypatch):
    parent = QWidget()
    original = _plans(tmp_path)
    target = BackgroundDialog(original, parent)
    path = tmp_path / "bad.json"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    try:
        for data in (b" " * (MAX_CONFIG_BYTES + 1), b"{", b"not-json", b"\xff",
                     b'{"version":2,"version":1}', json.dumps({"version": 999}).encode()):
            path.write_bytes(data)
            target.import_plans.click()
            assert target.configuration() == original
        assert len(warnings) == 6
    finally:
        target.reject()


def test_export_does_not_damage_existing_destination_on_commit_failure(tmp_path, qapp, monkeypatch):
    path = tmp_path / "existing.json"
    path.write_bytes(b"previous")
    monkeypatch.setattr(transfer.QSaveFile, "commit", lambda _: False)
    with pytest.raises(OSError):
        transfer.save_schedules(str(path), _plans(tmp_path))
    assert path.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("code", list(i18n.LANGUAGES))
def test_schedule_preview_flags_are_explicit_in_all_languages(qapp, tmp_path, code):
    original = i18n.current_language()
    i18n.set_language(code)
    parent = QWidget()
    preview = transfer.SchedulePreview(_plans(tmp_path), parent)
    try:
        preview.setAttribute(Qt.WA_DontShowOnScreen)
        preview.resize(620, 470)
        preview.show()
        qapp.processEvents()
        text = preview.text.toPlainText()
        assert i18n.tr("plans_active") + " · " + i18n.tr("auto_files") in text
        assert i18n.tr("plans_inactive") + " · " + i18n.tr("auto_files") in text
        assert all(i18n.tr("plans_priority_" + key) in text for key in ("low", "high"))
        assert all(i18n.tr("plans_template_" + key) in text for key in ("growth", "cleanup"))
        assert not preview.grab().isNull() and preview.text.isReadOnly()
    finally:
        preview.reject()
        i18n.set_language(original)


def test_import_ignores_external_activation_and_preserves_local_startup(qapp, tmp_path):
    path = tmp_path / "external.json"
    config = _plans(tmp_path)
    path.write_text(config.dumps(), encoding="utf-8-sig")
    draft = transfer.read_schedules(str(path))
    assert not draft.enabled and not draft.remember_notices
    parent = QWidget()
    dialog = BackgroundDialog(MonitorConfig(True), parent, startup=Registration(True, "fixture"))
    try:
        dialog._load_draft(draft)
        assert dialog.configuration() == replace(config, remember_notices=False)
        assert dialog.startup.isChecked()
    finally:
        dialog.reject()


def test_transfer_refuses_nonprinting_paths_in_both_directions(tmp_path):
    target = tmp_path / "plans.json"
    config = MonitorConfig(roots=(str(tmp_path / "hidden\u202ename"),))
    with pytest.raises(ValueError):
        transfer.save_schedules(str(target), config)
    assert not target.exists()
    target.write_text(config.dumps(), encoding="utf-8")
    with pytest.raises(ValueError):
        transfer.read_schedules(str(target))


@pytest.mark.parametrize("code", list(i18n.LANGUAGES))
def test_background_labels_fit_their_wrapped_text(qapp, code):
    from PySide6.QtWidgets import QLabel

    original = i18n.current_language()
    i18n.set_language(code)
    dialog = BackgroundDialog(MonitorConfig(), None)
    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.resize(640, 480)
        dialog.show()
        qapp.processEvents()
        assert dialog.mount_alerts.isVisible()
        labels = [label for label in dialog.findChildren(QLabel) if label.wordWrap() and label.buddy()]
        assert labels
        for label in labels:
            assert label.height() >= label.heightForWidth(label.width()), label.text()
    finally:
        dialog.reject()
        i18n.set_language(original)
