"""The results page lists the open folder like a file manager and keeps it in step with the folder tree."""

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSplitter, QWidget

from test_gui import _child, _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui.folder_contents import is_folder
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.results_view import CONTENTS_TAB, _pane_count
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.tree_model import NODE_ROLE, SIZE
from je_file_tree.gui.window_settings import RESULTS_PAGE


def _shown(window: MainWindow, sample_tree: Path) -> Node:
    outcome = analyse(scan(sample_tree))
    window.results.show_outcome(outcome)
    return outcome.result.root


def _listed(window: MainWindow) -> list[str]:
    view = window.results.contents.view
    model = view.model()
    root = view.rootIndex()
    return [model.index(row, 0, root).data(NODE_ROLE).name for row in range(model.rowCount(root))]


def test_a_finished_scan_opens_its_root_in_the_first_view(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    results = window.results
    assert results.tabs.currentIndex() == CONTENTS_TAB
    assert results.contents.folder is root
    assert _listed(window) == ["big.bin", "photos", "code", "notes.txt"]  # largest first, like the tree
    assert not results.contents.up.isEnabled()


def test_opening_going_up_and_walking_back_and_forward(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    contents = window.results.contents
    photos = _child(root, "photos")
    contents.open(photos)
    assert contents.folder is photos and sorted(_listed(window)) == ["a.jpg", "b.png"]
    assert window.results.selected_node() is photos  # the tree follows the opened folder
    assert contents.up.isEnabled()
    QTest.keyClick(contents.view, Qt.Key.Key_Backspace)
    assert contents.folder is root
    contents.breadcrumbs.step(-1)
    assert contents.folder is photos
    contents.breadcrumbs.step(1)
    assert contents.folder is root


def test_enter_opens_a_folder_and_a_file_only_selects(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    contents = window.results.contents
    code = _child(root, "code")
    contents.select(code)
    QTest.keyClick(contents.view, Qt.Key.Key_Return)
    assert contents.folder is code
    main = _child(code, "main.py")
    index = window.results.tree_model.index_for(main)
    contents.view.setCurrentIndex(index)
    assert window.results.selected_node() is main  # the row is the selection everywhere
    assert contents.folder is code  # picking a file in the list never leaves its folder
    contents.view.doubleClicked.emit(index)
    assert contents.folder is code


def test_picking_in_the_tree_opens_the_entrys_folder(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    results = window.results
    photos = _child(root, "photos")
    results.select_node(photos)
    assert results.contents.folder is photos
    picture = _child(photos, "a.jpg")
    results.select_node(picture)
    assert results.contents.folder is photos
    assert results.contents.view.currentIndex().data(NODE_ROLE) is picture


def test_a_list_row_does_not_reopen_itself_through_the_tree(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    results = window.results
    code = _child(root, "code")
    results.contents.view.setCurrentIndex(results.tree_model.index_for(code))
    assert results.selected_node() is code
    assert results.contents.folder is root  # a single click selects; only double-click or Enter opens


def test_a_link_to_a_folder_is_listed_but_never_opened(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    link = Node("linked", True, is_link=True, parent=root)
    assert not is_folder(link) and is_folder(root) and not is_folder(None)
    window.results.contents.open(link)
    assert window.results.contents.folder is root


def test_a_removed_folder_gives_way_to_the_nearest_folder_left(window: MainWindow, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    results = window.results
    photos = _child(root, "photos")
    results.contents.open(photos)
    results.tree_model.remove_many([photos])
    results.contents.follow()
    assert results.contents.folder is root
    assert "photos" not in _listed(window)


def test_the_list_follows_the_trees_columns_and_order(window: MainWindow, sample_tree: Path) -> None:
    _shown(window, sample_tree)
    results = window.results
    view = results.contents.view
    for column in range(results.tree_model.columnCount()):
        assert view.isColumnHidden(column) == results.tree.isColumnHidden(column)
    results.tree_columns.set_visible(SIZE, False)
    assert view.isColumnHidden(SIZE)
    results.tree_columns.set_visible(SIZE, True)
    view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert results.tree.header().sortIndicatorSection() == 0
    assert _listed(window) != ["big.bin", "photos", "code", "notes.txt"]  # the shared model sorted once
    results.tree.sortByColumn(SIZE, Qt.SortOrder.DescendingOrder)
    assert (view.header().sortIndicatorSection(), view.header().sortIndicatorOrder()) == (
        SIZE, Qt.SortOrder.DescendingOrder)
    assert _listed(window) == ["big.bin", "photos", "code", "notes.txt"]


def test_a_new_scan_empties_the_list(window: MainWindow, sample_tree: Path) -> None:
    _shown(window, sample_tree)
    window.results.begin_scan()
    assert window.results.contents.folder is None
    assert not window.results.contents.view.isEnabled()
    window.results.end_scan()


def test_list_actions_use_the_lists_selection(window: MainWindow, qapp: QApplication, sample_tree: Path) -> None:
    root = _shown(window, sample_tree)
    results = window.results
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.show()
    view = results.contents.view
    view.selectAll()
    view.setFocus()
    _wait(qapp, view.hasFocus)
    assert {node.name for node in results.focused_selection()} == {child.name for child in root.children}
    assert results.current_list() is view


def test_a_saved_two_pane_split_is_refused(qapp: QApplication, window: MainWindow) -> None:
    old = QSplitter()
    for _ in range(2):
        old.addWidget(QWidget())
    state = old.saveState()
    assert _pane_count(state) == 2 and _pane_count(QByteArray(b"junk")) == 0
    assert not window.results.restore_splitter(state)
    assert not window.results._splitter_initialized
    assert len(window.results.splitter.sizes()) == 3
