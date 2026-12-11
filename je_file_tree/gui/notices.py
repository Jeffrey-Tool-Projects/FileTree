"""Tell the user what happened without stopping the window: warnings and reports open beside it.

A move to the Recycle Bin, a permanent deletion or an undo ends with whatever needs saying: entries that
were skipped (already gone, changed since the scan, deleted twice), that failed, or whose record could
not be written. These used to open as modal dialogs, and the whole window waited for each to be
dismissed. Now they open as ordinary windows: the results stay usable, and a report stays open until
the user closes it. Nothing here decides anything: every question that approves a removal is still
asked, and asked modally, before the removal starts.

``present`` and ``warn`` are looked up on this module at every call, so a test can route them through
the modal calls it already captures (``test/conftest.py``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget


def show_beside(dialog: QDialog) -> bool:
    """Open ``dialog`` without blocking; True: its ``finished`` signal follows when the user closes it."""
    dialog.setModal(False)
    dialog.setWindowModality(Qt.WindowModality.NonModal)
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return True


def warn_beside(parent: QWidget, title: str, text: str) -> None:
    """A warning that opens beside the window and goes away when closed."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, QMessageBox.StandardButton.Ok, parent)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    present(box)


present = show_beside
warn = warn_beside
