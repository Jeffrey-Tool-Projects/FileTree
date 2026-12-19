"""The context menu of the Problems list, whose rows are recorded paths rather than scanned entries.

A problem row names a path the scan could not read. The menu shows the nearest scanned folder in the tree,
opens the path in the file manager, copies the selected paths and rescans the folder that holds them
(UI plan #309: the list had no context menu and allowed one row at a time).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMenu, QWidget

from je_file_tree.core.node import Node
from je_file_tree.gui import file_actions
from je_file_tree.gui.i18n import tr


def nearest_node(root: Node | None, path: str) -> Node | None:
    """The deepest scanned entry on the way to ``path``: the entry itself, or the folder that holds it.

    It descends one name per level instead of walking the tree, so it stays cheap on the GUI thread.
    """
    base = root.path if root is not None else None
    if root is None or base is None:
        return None
    relative = os.path.relpath(os.path.normpath(path), os.path.normpath(base)) if _inside(path, base) else None
    if relative is None:
        return None
    node = root
    for name in ([] if relative == os.curdir else relative.split(os.sep)):
        child = next((entry for entry in node.children if os.path.normcase(entry.name) == os.path.normcase(name)),
                     None)
        if child is None:
            break
        node = child
    return node


def _inside(path: str, base: str) -> bool:
    try:
        common = os.path.commonpath([os.path.normcase(os.path.normpath(path)),
                                     os.path.normcase(os.path.normpath(base))])
    except ValueError:  # another drive
        return False
    return common == os.path.normcase(os.path.normpath(base))


def show_problem_menu(parent: QWidget, paths: Sequence[str], root: Node | None, point: QPoint, *,
                      show_node: Callable[[Node], None], rescan: Callable[[Node], None]) -> QMenu | None:
    """Offer what can be done with the recorded ``paths``; nothing here changes a file."""
    if not paths:
        return None
    menu = QMenu(parent)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    target = nearest_node(root, paths[0])
    folder = target if target is None or target.is_dir else target.parent
    show = menu.addAction(tr("problem_show_in_tree"))
    show.setEnabled(target is not None)
    show.triggered.connect(lambda: target is not None and show_node(target))
    reveal = menu.addAction(tr("menu_reveal"))
    reveal.setEnabled(len(paths) == 1)
    reveal.triggered.connect(lambda: file_actions.reveal_in_file_manager(paths[0]))
    copy = menu.addAction(tr("menu_copy_path"))
    copy.triggered.connect(lambda: file_actions.copy_path("\n".join(paths)))
    menu.addSeparator()
    again = menu.addAction(tr("menu_rescan_here"))
    again.setEnabled(folder is not None and len(paths) == 1)
    again.triggered.connect(lambda: folder is not None and rescan(folder))
    menu.popup(point)
    return menu
