"""After a Recycle Bin move skipped entries that changed since the scan: rescan them, then ask again.

A move compares each entry with what the scan recorded and keeps it when it changed (a folder whose
contents a program is still writing, a file saved since). That keeps the approval honest, but from the
outside it looked as if the move did nothing. The notice now names those entries and offers to read
them again; once read, the usual move starts over with the usual questions, so nothing moves without a
fresh yes for what is there now. An entry directly in the scanned folder needs a new scan of all of it.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox

from je_file_tree.core.formatting import format_count
from je_file_tree.core.node import Node, folder_holding, outermost
from je_file_tree.gui import notices
from je_file_tree.gui.busy_notice import show_notice
from je_file_tree.gui.i18n import tr

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow

LISTED = 8  # entries named in the notice; the rest are counted


def entry_at(root: Node, path: str) -> Node | None:
    """The scanned entry at ``path`` in ``root`` (names compared as the system does); None when absent."""
    wanted = os.path.normcase(os.path.normpath(path))
    if root.path is not None and os.path.normcase(os.path.normpath(root.path)) == wanted:
        return root
    folder = folder_holding(root, os.path.dirname(path))
    if folder is None or folder.path is None:
        return None
    if os.path.normcase(os.path.normpath(folder.path)) != os.path.normcase(os.path.normpath(os.path.dirname(path))):
        return None
    name = os.path.normcase(os.path.basename(path.rstrip("\\/")))
    return next((child for child in folder.children if os.path.normcase(child.name) == name), None)


class TrashRetry:
    """Offer, rescan and ask again for one window's changed entries; one retry at a time."""

    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self._paths: list[str] = []
        self._folders: list[Node] = []
        self._waiting = False

    def offer(self, nodes: Sequence[Node]) -> None:
        """Name the entries that changed since the scan and offer *Rescan and try again* beside the window."""
        paths = [node.path for node in nodes if node.path]
        if not paths:
            return
        lines = [f"• {path}" for path in paths[:LISTED]]
        if len(paths) > LISTED:
            lines.append(tr("trash_more", count=format_count(len(paths) - LISTED)))
        box = QMessageBox(QMessageBox.Icon.Information, tr("result_changed_title"), "",
                          QMessageBox.StandardButton.Close, self.window)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(tr("trash_changed_retry", count=format_count(len(paths)), names="\n".join(lines)))
        retry = box.addButton(tr("trash_retry"), QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(retry)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.buttonClicked.connect(lambda button: button is retry and self.start(paths))
        notices.present(box)

    def start(self, paths: Sequence[str]) -> None:
        """Rescan the folders holding ``paths``, then move what is still there (with its questions)."""
        outcome = self.window.results.outcome
        if outcome is None or self._waiting:
            return
        root = outcome.result.root
        folders = []
        for path in paths:
            node = entry_at(root, path)
            if node is not None:
                folder = node if node.is_dir and not node.is_link else node.parent
                if folder is not None:
                    folders.append(folder)
        self._paths, self._folders = list(paths), outermost(folders)
        self._next()

    def rescanned(self, succeeded: bool) -> None:
        """A folder rescan this retry asked for ended; go on with the next one, or ask again."""
        if not self._waiting:
            return
        self._waiting = False
        if not succeeded:
            self._paths, self._folders = [], []
            return
        QTimer.singleShot(0, self._next)  # the window finishes showing the fresh folder first

    def _next(self) -> None:
        window = self.window
        if self._folders:
            folder = self._folders.pop(0)
            self._waiting = True  # a folder rescan, or a new scan of the whole scanned folder
            window.rescan_folder(folder)
            if self._waiting and window._worker is None:  # it could not start: say so and stop
                self._waiting = False
                self._paths, self._folders = [], []
                show_notice(window, tr("trash_retry_busy"), tr("trash_retry"))
            return
        outcome = window.results.outcome
        paths, self._paths = self._paths, []
        if outcome is None or not paths:
            return
        nodes = [node for path in paths if (node := entry_at(outcome.result.root, path)) is not None]
        if nodes:
            window.move_to_trash(nodes)
        else:
            show_notice(window, tr("trash_retry_gone"), tr("trash_retry"))
