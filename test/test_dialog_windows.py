"""Title-bar actions resize child windows without ending modal work or approving prompts."""

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QColorDialog, QDialog, QFileDialog, QInputDialog, QMessageBox, QTextEdit

from test_gui import window as window  # noqa: PLC0414 - shared fixture
from je_file_tree.gui.help_dialog import HelpDialog
from je_file_tree.gui.lazy_details import set_lazy_details
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.gui.optional_date import CalendarDialog
from je_file_tree.core.scanner import scan


def _settle(app):
    for _ in range(6):
        app.processEvents()


def _check_controls(dialog, app):
    _settle(app)
    flag = Qt.WindowType
    buttons = flag.WindowMinMaxButtonsHint | flag.WindowCloseButtonHint | flag.WindowSystemMenuHint
    assert dialog.windowFlags() & buttons == buttons
    assert not dialog.windowFlags() & flag.MSWindowsFixedSizeDialogHint
    initial = dialog.size()
    larger = initial + QSize(110, 85)
    dialog.resize(larger)
    _settle(app)
    assert dialog.size() == larger
    dialog.resize(initial)
    _settle(app)
    assert dialog.size() == initial
    modal = dialog.windowModality()
    dialog.showMaximized()
    _settle(app)
    assert dialog.isMaximized()
    dialog.showMinimized()
    _settle(app)
    assert dialog.isMinimized()
    dialog.showNormal()
    _settle(app)
    assert dialog.isVisible() and not dialog.isMinimized() and not dialog.isMaximized()
    assert dialog.windowModality() == modal


@pytest.mark.parametrize("factory", [HelpDialog, QInputDialog, QColorDialog, QFileDialog])
def test_tools_and_pickers_have_working_window_controls(window, qapp, factory):
    dialog = factory(window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.open()
    try:
        _check_controls(dialog, qapp)
        assert dialog.isModal()
    finally:
        dialog.reject()


def test_dialogs_named_after_a_menu_entry_drop_its_dots(window, qapp):
    dialog = QDialog(window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.setWindowTitle("Workspace templates…")
    dialog.show()
    try:
        assert dialog.windowTitle() == "Workspace templates"
        dialog.setWindowTitle("工作區範本…")  # after a change of the language
        assert dialog.windowTitle() == "工作區範本"
    finally:
        dialog.reject()


def test_nested_windows_keep_their_owner_and_selection(window, sample_tree, qapp):
    dialog = MediaDialog(scan(sample_tree).root, "auto", partial=False, parent=window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    calendar = CalendarDialog("2026-12-14", dialog)
    calendar.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    try:
        dialog.tabs.setCurrentIndex(1)
        _check_controls(dialog, qapp)
        assert dialog.tabs.currentIndex() == 1 and not dialog.isModal()
        calendar.open()
        _check_controls(calendar, qapp)
        assert calendar.calendar.selectedDate().toString(Qt.DateFormat.ISODate) == "2026-12-14"
        assert calendar.parentWidget() is dialog and calendar.isModal()
    finally:
        calendar.reject()
        dialog.reject()


def test_controls_return_when_a_polished_dialog_is_given_new_window_flags(window, qapp):
    calendar = CalendarDialog("2026-12-14", window)
    calendar.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    calendar.ensurePolished()
    calendar.setParent(window, Qt.WindowType.Dialog)  # what QDialog.open() does on macOS, with Qt.Sheet
    try:
        calendar.open()
        _check_controls(calendar, qapp)
    finally:
        calendar.reject()


def test_warning_and_expanded_details_stay_resizable_after_text_changes(window, qapp):
    buttons = QMessageBox.StandardButton
    box = QMessageBox(QMessageBox.Icon.Question, "Review", "Continue?", buttons.Yes | buttons.No, window)
    box.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    box.setDefaultButton(buttons.No)
    set_lazy_details(box, lambda: "some details\n" * 50)
    box.open()
    try:
        _check_controls(box, qapp)
        assert box.defaultButton() is box.button(buttons.No)
        more = next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.ActionRole)
        more.click()
        _settle(qapp)
        editor = box.findChild(QTextEdit)
        height = editor.height()
        chosen = box.size() + QSize(120, 160)
        box.resize(chosen)
        _settle(qapp)
        assert editor.height() > height
        box.setText("Updated notice")
        _settle(qapp)
        assert box.size() == chosen
        more.click()
        _settle(qapp)
        assert not editor.isVisible() and box.size() == chosen
        box.showMaximized()
        _settle(qapp)
        more.click()
        _settle(qapp)
        assert box.isMaximized() and editor.isVisible()
        box.showNormal()
        _settle(qapp)
        assert not box.isMaximized()
        assert box.clickedButton() is None
    finally:
        box.reject()


def test_help_opens_beside_the_window_once(qapp, tmp_path):
    from PySide6.QtCore import QSettings
    from je_file_tree.gui.app import create_window
    window = create_window(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    try:
        window.show_help()
        first = window._help_dialog
        assert first.isVisible() and not first.isModal(), "help never blocks the window"
        window.show_help()
        assert window._help_dialog is first
        first.close()
        qapp.processEvents()
    finally:
        window.close()
        window.deleteLater()
