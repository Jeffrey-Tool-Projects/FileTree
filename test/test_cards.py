"""Every list shows its rows as cards by default and keeps its table one click away."""

from pathlib import Path

from PySide6.QtCore import SIGNAL, QCoreApplication, QEvent, QItemSelectionModel, Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTableView

from test_gui import _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.core.compare import FolderChange
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cards import DETAILS, TABLE_FIRST, TILE_ROLE, TILES, CardSwitch, RowTileDelegate, Tile
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.results_view import AGE_TAB, CONTENTS_TAB, LARGEST_TAB
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.tree_model import NODE_ROLE
from je_file_tree.gui.window_settings import RESULTS_PAGE


def _shown(window: MainWindow, qapp: QApplication, sample_tree: Path):
    outcome = analyse(scan(sample_tree))
    window.results.show_outcome(outcome)
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.show()
    return outcome


def test_every_result_list_starts_in_its_default_view(window: MainWindow, qapp: QApplication,
                                                      sample_tree: Path) -> None:
    _shown(window, qapp, sample_tree)
    results = window.results
    switches = (results.largest_cards, results.search.cards, results.types_cards, results.age_cards,
                results.changes.cards, results.problems_cards, results.users.cards, results.programs.cards,
                results.ai.cards, results.git.cards)
    for cards in switches:
        if cards._key.removeprefix("card_view/") in TABLE_FIRST:  # lists read row by row open as tables
            assert cards.mode == DETAILS and cards.active is cards.table
        else:
            assert cards.mode == TILES and cards.active is cards.tiles
        assert cards.tiles.model() is cards.table.model()
        assert cards.tiles.selectionModel() is cards.table.selectionModel()


def test_the_rows_of_each_table_describe_their_cards(window: MainWindow, qapp: QApplication,
                                                     sample_tree: Path) -> None:
    _shown(window, qapp, sample_tree)
    results = window.results
    for model in (results.largest_model, results.types_model, results.age_model):
        tile = model.index(0, 0).data(TILE_ROLE)
        assert isinstance(tile, Tile) and tile.title and tile.caption
    largest = results.largest_model.index(0, 0)
    assert largest.data(TILE_ROLE).title == largest.data(NODE_ROLE).name
    results.problems_model.set_rows([(str(sample_tree / "locked"), "denied")])
    problem = results.problems_model.index(0, 0).data(TILE_ROLE)
    assert problem.icon == "problems" and problem.title == "locked"


def test_tiles_share_selection_activation_and_the_keyboard_with_the_table(window: MainWindow, qapp: QApplication,
                                                                         sample_tree: Path) -> None:
    outcome = _shown(window, qapp, sample_tree)
    results = window.results
    results.tabs.setCurrentIndex(LARGEST_TAB)
    cards = results.largest_cards
    cards.set_mode(TILES)
    _wait(qapp, cards.tiles.isVisible)
    first = cards.tiles.model().index(0, 0)
    cards.tiles.selectionModel().setCurrentIndex(
        first, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
    assert [index.row() for index in cards.table.selectionModel().selectedRows(0)] == [0]
    cards.tiles.setFocus()
    _wait(qapp, cards.tiles.hasFocus)
    assert cards.table.hasFocus()  # the tiles stand in for the table: list actions still find it
    assert [node.name for node in results.focused_selection()] == [outcome.largest[0].name]
    cards.tiles.doubleClicked.emit(first)  # forwarded to the table's own connection
    assert results.selected_node() is first.data(NODE_ROLE)


def test_opt_in_return_activates_one_selected_row_even_when_the_native_table_would_edit(qapp):
    class EditingTable(QTableView):
        def keyPressEvent(self, event):  # noqa: N802 - Qt
            edits.append(event.key())
            event.accept()

    table, edits, activated = EditingTable(), [], []
    model = QStandardItemModel(table)
    model.appendRow(QStandardItem("build.log"))
    table.setModel(model)
    cards = CardSwitch(table, "search")
    cards.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    cards.set_mode(DETAILS)
    table.activated.connect(lambda index: activated.append(index.data()))
    cards.show()
    qapp.processEvents()
    try:
        table.setCurrentIndex(model.index(0, 0))
        QTest.keyClick(table, Qt.Key.Key_Return)
        assert edits == [Qt.Key.Key_Return] and not activated
        cards.activate_on_return()
        assert cards._tiles is None
        QTest.keyClick(table, Qt.Key.Key_Return)
        assert activated == ["build.log"] and edits == [Qt.Key.Key_Return]
        table.clearSelection()
        QTest.keyClick(table, Qt.Key.Key_Return)
        assert activated == ["build.log"] and len(edits) == 2
        cards.set_mode(TILES)
        qapp.processEvents()
        cards.tiles.selectionModel().select(model.index(0, 0), QItemSelectionModel.SelectionFlag.Select)
        QTest.keyClick(cards.tiles, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
        assert activated == ["build.log", "build.log"]
    finally:
        cards.close()
        cards.deleteLater()


def test_change_cards_keep_the_selected_folder_through_sorting_and_reset_on_replacement(window: MainWindow) -> None:
    panel = window.results.changes
    cards = panel.cards
    node = Node("Photos", True, size=55)
    grew = FolderChange(node.name, node, 12, 55)
    gone = FolderChange("Archive", None, 90, None)
    panel.model.set_rows([gone, grew])
    cards.set_mode(TILES)
    first = cards.tiles.model().index(0, 0)
    assert first.data(NODE_ROLE) is node
    cards.tiles.setCurrentIndex(first)
    cards.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    cards.set_mode(DETAILS)
    selected, = cards.table.selectionModel().selectedRows()
    assert selected.row() == 1 and selected.data(NODE_ROLE) is node
    panel.model.set_rows([grew, gone])
    cards.set_mode(TILES)
    assert not cards.tiles.selectionModel().hasSelection()
    assert cards.tiles.model().index(0, 0).data(TILE_ROLE).title == "Archive"


def test_the_switch_keeps_the_cursor_and_is_remembered(window: MainWindow, qapp: QApplication,
                                                       sample_tree: Path) -> None:
    _shown(window, qapp, sample_tree)
    cards = window.results.age_cards
    cards.table.selectRow(1)
    cards.buttons[DETAILS].click()
    assert cards.active is cards.table and cards.table.currentIndex().row() == 1
    assert window.settings.value("card_view/age") == DETAILS
    other = QTableView()
    other.setModel(QStandardItemModel(1, 1, other))
    again = CardSwitch(other, "age")  # a new list reads the remembered choice
    try:
        assert again.mode == DETAILS
    finally:
        again.deleteLater()
    cards.set_mode(TILES)
    assert window.settings.value("card_view/age") == TILES


def test_tab_visits_the_visible_age_list_before_the_heatmap(window, qapp, sample_tree):
    _shown(window, qapp, sample_tree)
    window.results.tabs.setCurrentIndex(AGE_TAB)
    cards = window.results.age_cards
    cards.table.selectRow(1)
    for mode in (TILES, DETAILS, TILES):
        button = cards.buttons[mode]
        button.click()
        button.setFocus(Qt.FocusReason.TabFocusReason)
        qapp.processEvents()
        assert window.focusWidget() is button
        QTest.keyClick(button, Qt.Key.Key_Tab)
        assert window.focusWidget() is cards.active
        if mode == TILES:
            QTest.keyClick(cards.active, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
            assert window.focusWidget() is button
            QTest.keyClick(button, Qt.Key.Key_Tab)
            QTest.keyClick(cards.active, Qt.Key.Key_Tab)
            assert window.focusWidget() is window.results.modified_map.chart
        assert [index.row() for index in cards.active.selectionModel().selectedRows()] == [1]


def test_a_context_menu_on_a_tile_is_the_lists_menu(window: MainWindow, qapp: QApplication,
                                                     sample_tree: Path) -> None:
    _shown(window, qapp, sample_tree)
    results = window.results
    results.tabs.setCurrentIndex(LARGEST_TAB)
    cards = results.largest_cards
    cards.set_mode(TILES)
    _wait(qapp, lambda: cards.tiles.visualRect(cards.tiles.model().index(0, 0)).isValid()
          and cards.tiles.isVisible())
    asked = []
    results.node_menu_requested.disconnect()  # the window would open a real menu; record it only
    results.node_menu_requested.connect(lambda node, picked, _point: asked.append((node, picked)))
    point = cards.tiles.visualRect(cards.tiles.model().index(0, 0)).center()
    cards.tiles.customContextMenuRequested.emit(point)
    node = cards.tiles.model().index(0, 0).data(NODE_ROLE)
    assert asked == [(node, [node])]


def test_a_model_without_cards_still_shows_its_first_columns(qapp: QApplication) -> None:
    model = QStandardItemModel(1, 3)
    for column, text in enumerate(("report.pdf", "2 MB", "Documents")):
        model.setItem(0, column, QStandardItem(text))
    tile = RowTileDelegate(icon_name="file").tile(model.index(0, 0))
    assert tile == Tile("file", None, "report.pdf", "2 MB · Documents")
    model.setItem(0, 0, QStandardItem(""))
    assert RowTileDelegate().tile(model.index(0, 0)) is None  # a quiet card with the row's text only


def test_a_closed_list_leaves_nothing_connected_to_the_text_size(qapp: QApplication) -> None:
    controller = text_size_controller()
    signal = SIGNAL("changed(int)")
    before = controller.receivers(signal)
    model = QStandardItemModel(1, 1)
    table = QTableView()
    table.setModel(model)
    cards = CardSwitch(table, "leak-check")
    assert controller.receivers(signal) > before
    cards.deleteLater()
    QCoreApplication.sendPostedEvents(cards, QEvent.Type.DeferredDelete)
    assert controller.receivers(signal) == before  # no handler reaches the deleted tiles later
    controller.changed.emit(100)  # and the signal still runs cleanly


def test_narrow_tiles_fit_the_viewport_even_with_large_text(window, sample_tree, qapp):
    window.text_size_menu.choose(200)
    try:
        results = window.results
        results.show_outcome(analyse(scan(sample_tree)))
        results.tabs.setCurrentIndex(CONTENTS_TAB)
        tiles = results.contents.tiles
        window.pages.setCurrentIndex(RESULTS_PAGE)
        window.resize(640, 520)
        window.show()
        _wait(qapp, lambda: tiles.isVisible() and tiles.gridSize().isValid())
        assert tiles.gridSize().width() <= tiles.viewport().width()
        assert tiles.gridSize().height() > 3 * tiles.fontMetrics().height()
        assert tiles.horizontalScrollBar().maximum() == 0
    finally:
        window.text_size_menu.choose(100)


def test_tiles_sort_through_the_tables_own_indicator(window: MainWindow, qapp: QApplication,
                                                     sample_tree: Path) -> None:
    _shown(window, qapp, sample_tree)
    results = window.results
    results.tabs.setCurrentIndex(LARGEST_TAB)
    cards = results.largest_cards
    cards.set_mode(TILES)
    _wait(qapp, cards.tiles.isVisible)
    sort = cards.sort
    assert not sort.isHidden() and sort.column.count() >= 2
    header = cards.table.horizontalHeader()
    assert sort.column.currentData() == header.sortIndicatorSection()
    before = header.sortIndicatorOrder()
    sort.order.click()
    assert header.sortIndicatorOrder() != before
    name = next(i for i in range(sort.column.count()) if sort.column.itemData(i) != header.sortIndicatorSection())
    sort.column.setCurrentIndex(name)
    sort.column.activated.emit(name)
    assert header.sortIndicatorSection() == sort.column.itemData(name)
    cards.set_mode(DETAILS)
    assert sort.isHidden(), "the table sorts by its own column titles"
