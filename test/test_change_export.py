"""The explicit sharing action and the default save action must never fire together."""

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyle, QStyleOptionToolButton

from je_file_tree.gui.change_export import ChangePageButton
from je_file_tree.gui.i18n import LANGUAGES, current_language, set_language, tr


@pytest.fixture
def button(qapp):
    control = ChangePageButton(tr("delta_preview"))
    control.show()
    control.setFocus()
    qapp.processEvents()
    yield control
    control.close()
    control.deleteLater()


def _arrow(button):
    option = QStyleOptionToolButton()
    button.initStyleOption(option)
    return button.style().subControlRect(QStyle.ComplexControl.CC_ToolButton, option,
                                         QStyle.SubControl.SC_ToolButtonMenu, button).center()


@pytest.mark.parametrize("opener", ["down", "alt-down", "mouse"])
@pytest.mark.parametrize("action", ["full", "shared", "cancel"])
def test_choose_exactly_one_action_or_cancel(qapp, button, opener, action):
    requested = []
    button.requested.connect(requested.append)
    menu = button.menu()
    seen = []

    def pick():
        seen.append(menu.isVisible())
        try:
            if action == "cancel":
                QTest.keyClick(menu, Qt.Key.Key_Escape)
            else:
                menu.setActiveAction(getattr(button, action))
                QTest.keyClick(menu, Qt.Key.Key_Return)
        finally:
            menu.close()

    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, pick))
    if opener == "mouse":
        QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=_arrow(button))
    else:
        modifiers = Qt.KeyboardModifier.AltModifier if opener == "alt-down" else Qt.KeyboardModifier.NoModifier
        QTest.keyClick(button, Qt.Key.Key_Down, modifiers)
    qapp.processEvents()
    assert seen == [True] and not menu.isVisible(), (button.rect(), _arrow(button), requested)
    assert requested == ([] if action == "cancel" else [action == "shared"])
    requested.clear()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert requested == [False]


def test_actions_and_accessible_descriptions_follow_language_changes(button):
    previous = current_language()
    try:
        for code in LANGUAGES:
            set_language(code)
            button.retranslate(tr("delta_preview"))
            assert button.text() == tr("delta_page_short")
            assert button.accessibleName() == button.full.text() == tr("delta_save_full")
            assert button.shared.text() == tr("delta_save_shared") != button.full.text()
            assert tr("delta_shared_hint") in button.accessibleDescription() == button.toolTip()
    finally:
        set_language(previous)
