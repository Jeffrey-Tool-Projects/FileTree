"""Expand all / collapse all in the folder tree: bounded, folders only, no archives or links opened."""

import time

from PySide6.QtWidgets import QTreeView

from test_gui import window as window  # noqa: PLC0414
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.tree_expand import collapse_all, expand_below
from je_file_tree.gui.tree_model import FolderTreeModel


def _tree(width, depth):
    """A synthetic folder tree: ``width`` folders per level, ``depth`` levels, one file in each folder."""
    root = Node("C:\\", True)
    level = [root]
    for _ in range(depth):
        following = []
        for parent in level:
            children = [Node(f"f{i}", True) for i in range(width)] + [Node("file.bin", False, size=1)]
            parent.children = children
            for child in children:
                child.parent = parent
            following.extend(child for child in children if child.is_dir)
        level = following
    for node in reversed(list(root.iter_nodes())):
        if node.is_dir:
            node.size = sum(child.size for child in node.children)
    return root


def _view(root):
    model = FolderTreeModel()
    model.set_root(root)
    view = QTreeView()
    view.setModel(model)
    return model, view


def test_expanding_opens_folders_only_and_stops_at_the_limit(qapp):
    model, view = _view(_tree(3, 4))  # the root row, then 3, 9, 27 and 81 folders; the last 81 are empty
    opened, whole = expand_below(view)
    assert whole and opened == 1 + 3 + 9 + 27
    top = model.index(0, 0)
    assert view.isExpanded(top) and view.isExpanded(model.index(0, 0, top))
    collapse_all(view)
    assert not view.isExpanded(top)
    opened, whole = expand_below(view, limit=5)
    assert (opened, whole) == (5, False)
    # Breadth first: the root and its three folders, then the first folder one level down.
    assert [view.isExpanded(model.index(row, 0, top)) for row in range(3)] == [True, True, True]


def test_expanding_from_one_folder_leaves_its_siblings_closed(qapp):
    model, view = _view(_tree(2, 3))
    top = model.index(0, 0)
    first, second = model.index(0, 0, top), model.index(1, 0, top)
    opened, whole = expand_below(view, first)
    assert whole and opened == 3 and view.isExpanded(first) and not view.isExpanded(second)


def test_links_are_never_opened(qapp):
    root = _tree(2, 2)
    link = root.children[0]
    link.is_link = True
    model, view = _view(root)
    expand_below(view)
    top = model.index(0, 0)
    shown = {model.index(row, 0, top).data(): view.isExpanded(model.index(row, 0, top))
             for row in range(model.rowCount(top))}
    assert shown[link.name] is False and shown[root.children[1].name] is True


def test_two_thousand_folders_open_quickly(qapp):
    model, view = _view(_tree(8, 5))  # 4,681 folders that hold something
    started = time.perf_counter()
    opened, whole = expand_below(view)
    elapsed = time.perf_counter() - started
    assert (opened, whole) == (2000, False)
    assert elapsed < 10


def test_window_actions_and_menu_entry(window, qapp, sample_tree):
    window.results.show_outcome(analyse(scan(sample_tree)))
    window._update_actions()
    tree = window.results.tree
    assert window._actions["expand_all"].isEnabled()
    assert window._actions["expand_all"].shortcut().toString() == "Shift+F4"
    window.expand_tree()
    model = tree.model()
    expanded = [model.index(row, 0).data() for row in range(model.rowCount(model.index(0, 0)))
                if tree.isExpanded(model.index(row, 0, model.index(0, 0)))]
    assert tree.isExpanded(model.index(0, 0)) or expanded
    window.collapse_tree()
    assert not tree.isExpanded(model.index(0, 0))
