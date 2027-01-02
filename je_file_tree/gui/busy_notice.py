"""Explain waits for scans and file operations in the status bar and one nonmodal warning per tab."""

from __future__ import annotations

from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QMainWindow, QMenu, QMenuBar, QWidget,
)

from je_file_tree.gui import notices
from je_file_tree.gui.i18n import tr

NOTICE_MS = 8000  # as long as the window's other status messages


def action_name(text: str) -> str:
    """A menu text as it reads in a sentence: no mnemonic ampersands or trailing ellipsis."""
    name = text.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()
    for ending in ("…", "..."):
        if name.endswith(ending):
            name = name[:-len(ending)].rstrip()
    return name


def busy_text(action: str, *, scanning: bool) -> str:
    """The notice for ``action``, which waits for the running scan or for another operation."""
    return tr("busy_scanning" if scanning else "busy_operation", action=action_name(action))


def show_busy(window: QMainWindow, action: str, *, scanning: bool) -> str:
    """Show why ``action`` did not start and return the text."""
    text = busy_text(action, scanning=scanning)
    return show_notice(window, text, action_name(action))


def disabled_action(widget: QWidget, event: QMouseEvent) -> str:
    """Name the disabled command or input under a click, without using the contents of an editor."""
    if isinstance(widget, (QMenu, QMenuBar)):
        action = widget.actionAt(event.position().toPoint())
        if action is not None and not action.isSeparator() and not action.isEnabled():
            return action.text()
    elif not widget.isEnabled():
        if isinstance(widget, QAbstractButton):
            return widget.accessibleName() or widget.text() or widget.toolTip() or tr("shortcuts_command")
        if isinstance(widget, (QLineEdit, QComboBox, QAbstractSpinBox)):
            return widget.accessibleName() or widget.toolTip() or tr("report_field")
    return ""


def show_notice(window: QMainWindow, text: str, title: str) -> str:
    """Warn with ``text`` in a message box beside the window (one at a time) and the status bar; returns it.

    The box opens without blocking (``notices.warn_once``): the window keeps working while it is open.
    """
    window.statusBar().showMessage(text, NOTICE_MS)
    notices.warn_once(window, title, text)
    return text
