"""The newest change inside each folder: computed off the GUI thread, only while the column is shown."""

import threading

from test_gui import _wait, window as window  # noqa: PLC0414
from je_file_tree.core.newest import newest_inside
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.tree_model import COLUMN_KEYS, NEWEST


def _link(parent, *children):
    parent.children = list(children)
    for child in children:
        child.parent = parent
    return parent


def test_a_folder_takes_the_newest_time_found_anywhere_below_it():
    deep = _link(Node("deep", True, modified=10), Node("edited.txt", False, modified=500))
    middle = _link(Node("middle", True, modified=20), deep, Node("old.txt", False, modified=5))
    linked = Node("link", True, modified=900, is_link=True)
    root = _link(Node("root", True, modified=30), middle, linked, Node("empty", True, modified=40))
    newest = newest_inside(root)
    assert newest[deep] == newest[middle] == 500
    assert newest[root] == 900  # a link counts with its own time
    assert linked not in newest and newest[root.children[2]] == 40
    stop = threading.Event()
    stop.set()
    assert newest_inside(root, stop) is None


def test_deep_trees_need_no_recursion():
    root = folder = Node("root", True)
    for depth in range(5000):
        child = Node(f"d{depth}", True, modified=depth)
        _link(folder, child)
        folder = child
    assert newest_inside(root)[root] == 4999


def test_the_column_fills_in_only_while_shown(window, qapp, sample_tree):
    window.results.show_outcome(analyse(scan(sample_tree)))
    model, newest = window.results.tree_model, window.results.newest
    root = model.root
    assert COLUMN_KEYS[NEWEST] == "column_newest"
    assert window.results.tree.isColumnHidden(NEWEST)  # not in the default columns: nothing is computed
    qapp.processEvents()
    assert not newest.busy and model.newest_of(root) is None
    window.results.tree_columns.set_visible(NEWEST, True)
    _wait(qapp, lambda: model.newest_of(root) is not None)
    latest = max(node.modified for node in root.iter_nodes())
    assert model.newest_of(root) == latest
    text = model.data(model.index(0, NEWEST))
    assert text and text[:4].isdigit()
    window.results.tree_columns.set_visible(NEWEST, False)


def test_a_rescanned_folder_is_filled_in_even_when_the_root_totals_stay_the_same(window, qapp, sample_tree):
    window.results.show_outcome(analyse(scan(sample_tree)))
    model = window.results.tree_model
    root = model.root
    window.results.tree_columns.set_visible(NEWEST, True)
    _wait(qapp, lambda: model.newest_of(root) is not None)
    folder = next(node for node in root.children if node.is_dir and node.children)
    window.rescan_folder(folder)
    _wait(qapp, lambda: not window.scan_running)
    fresh = next(node for node in root.children if node.name == folder.name)
    assert fresh is not folder  # new nodes, the same totals at the root
    _wait(qapp, lambda: model.newest_of(fresh) is not None)
    assert model.newest_of(fresh) == max(node.modified for node in fresh.iter_nodes())
    window.results.tree_columns.set_visible(NEWEST, False)
