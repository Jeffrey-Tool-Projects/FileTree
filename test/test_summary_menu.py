"""File types and Age offer a menu: open the row's files, copy the rows, export the list."""

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMenu

from je_file_tree.core.analysis import AGES
from je_file_tree.core.scanner import scan
from je_file_tree.gui import results_build, summary_menu
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CHART_TAB, LARGEST_TAB, TYPES_TAB
from je_file_tree.gui.treemap_widget import BY_AGE, BY_SIZE
from je_file_tree.gui.scan_worker import analyse

from test_gui import _wait, window as window  # noqa: PLC0414 - shared fixture


def _actions(shown):
    return {action.text(): action for action in shown[-1].actions() if action.text()}


def test_type_and_age_rows_have_a_menu(window, qapp, tmp_path, monkeypatch):
    for name, size in (("a.txt", 3), ("b.jpg", 5)):
        (tmp_path / name).write_bytes(b"x" * size)
    results = window.results
    results.show_outcome(analyse(scan(tmp_path)))
    shown, exports, copied = [], [], []
    monkeypatch.setattr(QMenu, "popup", lambda self, _point, _action=None: shown.append(self))
    monkeypatch.setattr(summary_menu, "copy_selected", copied.append)
    results.export_list_requested.disconnect()
    results.export_list_requested.connect(lambda: exports.append(True))
    results.tabs.setCurrentIndex(TYPES_TAB)
    table = results.types_table
    table.customContextMenuRequested.emit(table.visualRect(table.model().index(0, 0)).center())
    actions = _actions(shown)
    assert list(actions) == [tr("summary_open_type"), tr("summary_copy"), tr("action_export_list")]
    actions[tr("summary_copy")].trigger()
    assert copied == [table], "the rows are copied by the list's own copy (tested in test_clipboard_copy)"
    actions[tr("action_export_list")].trigger()
    assert exports == [True]
    actions[tr("summary_open_type")].trigger()
    assert results.tabs.currentIndex() == LARGEST_TAB
    _wait(qapp, lambda: results._focus_worker is None)
    calls = []
    monkeypatch.setattr(results_build, "show_summary_menu",
                        lambda view, point, **options: calls.append((view, options)))
    cards = results.age_cards
    cards.menu_requested.emit(cards.tiles, QPoint(1, 1))  # the tiles' menu is the table's
    view, options = calls[-1]
    assert view is cards.tiles and options["open_key"] == "summary_open_age"
    assert options["copy_from"] is results.age_table, "tiles copy their table's rows and column titles"


def test_the_age_legend_opens_the_largest_files_of_that_age(window, sample_tree):
    results = window.results
    results.show_outcome(analyse(scan(sample_tree)))
    results.tabs.setCurrentIndex(CHART_TAB)
    results.charts.treemap.set_colour_mode(BY_AGE)
    results._show_legend()
    assert [label.property("legend_key") for label in results._legend.labels()] == [*AGES, ""]
    results._legend.chosen.emit(AGES[0])
    assert results.tabs.currentIndex() == LARGEST_TAB and results._focus == ("age", AGES[0])
    results.charts.treemap.set_colour_mode(BY_SIZE)
    results._show_legend()
    assert not any(label.property("legend_key") for label in results._legend.labels()), "sizes open nothing"
