"""Say why an action did nothing: a scan or another operation is running and it has to wait.

While a scan runs (or a move to the Recycle Bin, a deletion, an undo or a review in this or another
tab), the actions that would read or change the scanned entries cannot start. Pressing one used to do
nothing at all; now it stays enabled and, when used, says why it waits and what ends the wait. The
notice is a status bar message while a scan runs, and a warning box beside the window (it does not
block it) as well when another operation is what it waits for.
"""

from __future__ import annotations

from PySide6.QtWidgets import QMainWindow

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
    """Show why ``action`` did not start; returns the text.

    While a scan runs, its bar already shows why everything waits, so the status bar says it: a warning box
    for every action used during a scan was too loud (UI plan #307). Another operation's wait still gets the
    box beside the window, since nothing else on screen may show it.
    """
    text = busy_text(action, scanning=scanning)
    if scanning:
        window.statusBar().showMessage(text, NOTICE_MS)
        return text
    return show_notice(window, text, action_name(action))


def show_notice(window: QMainWindow, text: str, title: str) -> str:
    """Warn with ``text`` in a message box beside the window (one at a time) and the status bar; returns it.

    The box opens without blocking (``notices.warn_once``): the window keeps working while it is open.
    """
    window.statusBar().showMessage(text, NOTICE_MS)
    notices.warn_once(window, title, text)
    return text
