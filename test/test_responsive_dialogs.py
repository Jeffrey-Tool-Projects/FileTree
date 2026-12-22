"""Large translated controls reflow while the user's choices and shortcuts stay intact."""

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout

from je_file_tree.core.background import MonitorConfig
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog
from je_file_tree.gui.custom_rules_dialog import CustomRulesDialog
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.gui.startup_state import WorkspaceState
from je_file_tree.gui.workspace_templates_dialog import WorkspaceTemplatesDialog
from je_file_tree.gui.background_dialog import BackgroundDialog
from je_file_tree.gui.dialog_cards import DialogCheckBox, DialogRow, dialog_body, stack_widgets
from je_file_tree.gui.history import HistorySettings
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.optional_date import OptionalDateEdit
from je_file_tree.gui.scan_presets import ScanPreset, ScanPresetsDialog, write_presets
from je_file_tree.gui.settings_dialog import SettingsDialog
from test_gui import _wait, window as window  # noqa: PLC0414 - shared fixture


def test_action_row_responds_to_translation_and_width_changes(qapp):
    dialog = QDialog()
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    edit, action = QLineEdit("retained"), QPushButton("OK")
    row = DialogRow(edit, action, stretch=0)
    dialog_body(dialog).addWidget(row)
    dialog.resize(edit.sizeHint().width() + action.sizeHint().width() + 60, 250)
    dialog.show()
    try:
        _wait(qapp, lambda: edit.geometry().right() < action.geometry().left())
        action.setText("Compare this scan")
        dialog.resize(max(edit.sizeHint().width(), action.sizeHint().width()) + 30, 250)
        _wait(qapp, lambda: edit.geometry().bottom() < action.geometry().top())
        assert action.width() >= action.minimumSizeHint().width()
        assert row.rect().contains(action.geometry())
        dialog.resize(edit.sizeHint().width() + action.sizeHint().width() + 60, 250)
        _wait(qapp, lambda: edit.geometry().right() < action.geometry().left())
        assert edit.text() == "retained"
    finally:
        dialog.close()
        dialog.deleteLater()


def test_wrapped_caption_keeps_text_and_keyboard_activation(qapp):
    caption = "Enable monitoring for changes to files on the selected drive"
    dialog = QDialog()
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    check = DialogCheckBox(caption)
    dialog_body(dialog).addWidget(check)
    dialog.resize(check.sizeHint().width() // 2, 300)
    dialog.show()
    try:
        _wait(qapp, lambda: check.height() >= check.heightForWidth(check.width()) > check.sizeHint().height())
        assert not dialog.grab().isNull()
        QTest.keyClick(check, Qt.Key.Key_Space)
        assert check.isChecked() and check.text() == caption
        assert not dialog.findChild(QScrollArea).horizontalScrollBar().maximum()
    finally:
        dialog.close()
        dialog.deleteLater()


def test_settings_and_monitoring_fit_a_small_display_at_double_text(window, qapp):
    menu = window.text_size_menu
    original = menu.controller.choice
    menu.choose(200)
    try:
        for dialog in (SettingsDialog(window), HistorySettings(window.settings, window),
                       BackgroundDialog(MonitorConfig(), window)):
            dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            dialog.resize(460, 350)
            dialog.show()
            qapp.processEvents()
            assert dialog.width() == 460 and dialog.height() == 350
            assert not dialog.grab().isNull()
            dialog.close()
            dialog.deleteLater()
    finally:
        menu.choose(original)


def test_narrow_date_editor_preserves_input_and_all_actions(qapp):
    dialog = QDialog()
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    date = OptionalDateEdit("2026-12-14")
    dialog_body(dialog).addWidget(date)
    dialog.resize(max(item.sizeHint().width() for item in (date.edit, date.choose_button, date.clear_button)) + 40,
                  280)
    dialog.show()
    try:
        _wait(qapp, lambda: date.edit.geometry().bottom() < date.choose_button.geometry().top())
        assert date.text() == "2026-12-14"
        assert date.choose_button.geometry().bottom() < date.clear_button.geometry().top()
        assert date.edit.width() >= date.edit.sizeHint().width()
        date.clear_button.click()
        assert not date.text()
    finally:
        dialog.close()
        dialog.deleteLater()


def test_large_text_editors_keep_their_window_inside_the_viewport(window, sample_tree, qapp):
    menu = window.text_size_menu
    original = menu.controller.choice
    menu.choose(200)
    state = WorkspaceState((None,), 0, (ScanOptions(),))
    try:
        for dialog in (WorkspaceTemplatesDialog(window.settings, state, window),
                       CustomRulesDialog((), window), CleanupPolicyDialog(CleanupPolicy(), None, "auto", window),
                       MediaDialog(scan(sample_tree).root, "auto", partial=False, parent=window)):
            dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            dialog.resize(640, 480)
            dialog.show()
            try:
                qapp.processEvents()
                assert dialog.width() == 640 and dialog.height() == 480
                scroll = dialog.findChild(QScrollArea)
                assert scroll.viewport().height() + scroll.verticalScrollBar().maximum() >= scroll.widget().height()
                assert not dialog.grab().isNull()
            finally:
                dialog.reject()
                dialog.deleteLater()
    finally:
        menu.choose(original)


def test_row_grows_for_a_check_box_caption_wrapped_beside_other_controls(qapp):
    from PySide6.QtWidgets import QComboBox, QVBoxLayout, QWidget
    page = QWidget()
    page.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    combo = QComboBox()
    combo.addItem("Full read of every header")
    box = DialogCheckBox("Reuse verified headers from the local index")
    row = DialogRow(combo, box)
    layout = QVBoxLayout(page)
    layout.addWidget(row)
    layout.addStretch()
    page.show()
    try:
        for width in range(200, 900, 10):  # the narrowest width that still keeps them side by side
            page.resize(width, 300)
            for _ in range(6):
                qapp.processEvents()
            if box.y() == combo.y():
                break
        assert box.y() == combo.y()
        assert box.heightForWidth(box.width()) > box.sizeHint().height()
        assert row.height() >= box.heightForWidth(box.width())
        assert box.height() >= box.heightForWidth(box.width())
        page.resize(1600, 300)
        for _ in range(6):
            qapp.processEvents()
        assert row.minimumHeight() == 0 and box.heightForWidth(box.width()) == box.sizeHint().height()
    finally:
        page.close()


def test_the_media_page_says_which_button_fills_its_empty_lists(window, sample_tree, qapp):
    dialog = MediaDialog(scan(sample_tree).root, "auto", partial=False, parent=window)
    try:
        assert dialog.read.property("role") == "primary"
        hints = [hint.label for hint in dialog._hints]
        assert hints and all(dialog.read.text() in label.text() for label in hints)
        dialog.read.click()
        assert not any(label.text() for label in hints)
        _wait(qapp, lambda: dialog.worker is None)
        assert not any(label.text() for label in hints)
    finally:
        dialog.close()
        dialog.deleteLater()


def test_a_lone_button_keeps_its_own_width_below_a_list(qapp):
    dialog = QDialog()
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    above, action = QPlainTextEdit(), QPushButton("Stop")
    stack_widgets(QVBoxLayout(dialog), (above, action), above)
    dialog.resize(600, 300)
    dialog.show()
    try:
        _wait(qapp, lambda: above.width() > 500)
        assert action.width() == action.sizeHint().width() and action.x() == above.x()
        assert above.height() > 150, "the list takes the spare height"
        action.setText("Stop reading this very long list of folders")
        _wait(qapp, lambda: action.width() >= action.sizeHint().width())
    finally:
        dialog.close()


def test_saved_scan_presets_are_announced_until_one_is_chosen(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "presets.ini"), QSettings.Format.IniFormat)
    dialog = ScanPresetsDialog(settings, "", ScanOptions())
    assert dialog.list.placeholderText() == tr("presets_empty")
    write_presets(settings, (ScanPreset("Photos", str(tmp_path), ScanOptions()),))
    dialog = ScanPresetsDialog(settings, "", ScanOptions())
    assert dialog.list.count() == 1 and dialog.list.currentIndex() == -1
    assert dialog.list.placeholderText() == tr("presets_select"), "it must not say that nothing is saved"
