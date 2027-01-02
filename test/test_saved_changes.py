"""Compare the already imported scans, with the same filters and full CSV as the console."""

import csv
from dataclasses import replace
import threading
from xml.etree.ElementTree import fromstring

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QHeaderView, QStyleOptionViewItem

from test_gui import _wait
from test_scan_overview import _check_comparison_navigation, _check_status_navigation, _save
from je_file_tree.core import compare, export
from je_file_tree.core.formatting import format_change, format_count
from je_file_tree.core.node import Node
from je_file_tree.core.scan_overview import DEFAULT_ROWS, import_scan
from je_file_tree.gui.cards import DETAILS, TILE_ROLE
from je_file_tree.gui.changes_panel import ChangesPanel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_parts import _table
from je_file_tree.gui.saved_changes import SavedChangesDialog
from je_file_tree.gui.tables import ChangesModel, TableSortProxy
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.tree_model import NODE_ROLE


@pytest.fixture
def scans(tmp_path):
    old = _save(tmp_path / "Earlier.json", {"Strasse": (9000, {"2026": 5000}), "old": 0})
    new = _save(tmp_path / "Today.json", {"Strasse": (9500, {"2026": 8000}), "new": 0, r"literal\name": 100})
    third = _save(tmp_path / "Other.json", {"Strasse": 100})
    return [import_scan(file) for file in (old, new, third)]


@pytest.fixture
def open_dialog(qapp):
    dialogs = []

    def create(entries):
        dialog = SavedChangesDialog(entries, "B")
        dialogs.append(dialog)
        _wait(qapp, lambda: dialog._current is None)
        return dialog

    yield create
    for dialog in dialogs:
        dialog.shutdown()
        dialog.deleteLater()


def test_saved_status_wraps_and_preserves_keyboard_order(open_dialog, qapp, scans):
    dialog = open_dialog(scans)
    _check_status_navigation(dialog, dialog.csv, qapp)


def _click(qapp, dialog, button):
    button.click()
    _wait(qapp, lambda: dialog._current is None)


def _changes(dialog):
    return [(row.path, row.change) for row in dialog.model.rows()]


@pytest.fixture(params=["live", "saved"])
def large_comparison(request, qapp, closed_windows_gone, open_dialog, scans):
    controller = text_size_controller()
    previous = controller.choice
    controller.apply(200)
    try:
        if request.param == "live":
            model = ChangesModel()
            proxy = TableSortProxy(model)
            proxy.setSourceModel(model)
            panel = ChangesPanel(_table(proxy), model)
            panel.cards.set_mode(DETAILS)
        else:
            panel = open_dialog(scans)
        panel.resize(5 * panel.table.fontMetrics().horizontalAdvance("Photos/Summer "), panel.height())
        panel.show()
        yield panel
        panel.close()
        if request.param == "live":
            panel.deleteLater()
    finally:
        controller.apply(previous)


def test_changes_table_keyboard_navigation(large_comparison, qapp):
    rows = [compare.FolderChange(name, None, 1024, 2048) for name in ("Photos", "Music")]
    large_comparison.model.set_rows(rows)
    _check_comparison_navigation(large_comparison.table, qapp)


def _painted_text(table, index):
    """Read the text Qt actually draws, including wrapping and elision, without comparing font pixels."""
    output = QBuffer()
    assert output.open(QIODevice.OpenModeFlag.WriteOnly)
    svg = QSvgGenerator()
    svg.setOutputDevice(output)
    option = QStyleOptionViewItem()
    table.initViewItemOption(option)
    option.rect = table.visualRect(index)
    with QPainter(svg) as painter:
        table.itemDelegateForIndex(index).paint(painter, option, index)
    document = fromstring(bytes(output.data()))  # noqa: S314 - trusted bytes from our own Qt SVG generator
    return "".join(node.text or "" for node in document.iterfind(".//{*}text"))


@pytest.mark.parametrize("prefix", ["", "My Albums/" * 20], ids=["short", "long"])
def test_large_text_keeps_folder_names_distinct_in_both_comparisons(large_comparison, prefix, qapp):
    panel = large_comparison
    table = panel.table
    paths = {prefix + name: name for name in ("Photos/Trips", "Photos/Summer")}
    panel.model.set_rows([compare.FolderChange(path, None, 1024, 2048) for path in paths])
    qapp.processEvents()
    folders = [table.model().index(row, 0) for row in range(table.model().rowCount())]
    assert {index.data(Qt.ItemDataRole.ToolTipRole) for index in folders} == set(paths)
    for index in folders:
        path = index.data().replace("\\", "/")
        assert path == index.data(Qt.ItemDataRole.ToolTipRole)
        assert _painted_text(table, index).replace("\\", "/").endswith(paths[path])
    assert table.model().columnCount() == 4
    for column in (1, 2, 3):
        assert table.columnWidth(column) >= table.fontMetrics().horizontalAdvance("−1,023.9 MB")
        assert table.horizontalHeader().sectionResizeMode(column) == QHeaderView.ResizeMode.Interactive
    adjusted = table.columnWidth(3) + table.fontMetrics().height()
    table.setColumnWidth(3, adjusted)
    text_size_controller().apply(150)
    assert table.columnWidth(3) == round(adjusted * 0.75)
    text_size_controller().apply(200)
    assert table.columnWidth(3) == adjusted


def test_direction_and_recorded_paths_survive_sort_swap_and_pair_selection(qapp, open_dialog, scans):
    d = open_dialog(scans)
    assert d.before.currentText().startswith("Earlier") and d.after.currentText().startswith("Today")
    assert _changes(d) == [("Strasse/2026", 3000), ("", 600), ("Strasse", 500), (r"literal\name", 100),
                           ("new", 0), ("old", 0)]
    assert all(row.node is None for row in d.model.rows())
    assert format_change(600) in d.summary.text()
    assert d.model.headerData(2, Qt.Orientation.Horizontal) == tr("saved_after")
    assert d.model.index(0, 0).data() == "Strasse/2026"
    assert d.model.index(3, 0).data() == r"literal\name"
    assert d.model.index(4, 1).data() == tr("changes_new") and d.model.index(4, 2).data() == "0 B"
    assert d.model.index(5, 2).data() == tr("changes_gone")
    d.table.sortByColumn(3, Qt.SortOrder.AscendingOrder)
    assert [row.change for row in d.model.rows()] == [0, 0, 100, 500, 600, 3000]
    _click(qapp, d, d.swap)
    assert (d.before.currentIndex(), d.after.currentIndex()) == (1, 0)
    assert format_change(-600) in d.summary.text()
    assert dict(_changes(d))["Strasse/2026"] == -3000
    d.after.setCurrentIndex(1)
    assert not d.apply.isEnabled() and not d.csv.isEnabled() and not d.model.rows()
    assert d.status.text() == tr("saved_distinct")
    d.after.setCurrentIndex(2)
    _click(qapp, d, d.apply)
    assert format_change(-9500, "B") in d.summary.text()


def test_saved_paths_keep_original_separators_and_escape_surrogates(tmp_path, open_dialog, scans):
    old = import_scan(_save(tmp_path / "Desk.json", {"one": (5, {"old\udcff": 5})}))
    dialog = open_dialog([replace(old, label="Desk\ud800top"), scans[1]])
    row = next(i for i, item in enumerate(dialog.model.rows()) if item.path == "one/old\udcff")
    index = dialog.table.model().index(row, 0)
    assert index.data() == index.data(Qt.ItemDataRole.ToolTipRole) == r"one/old\udcff"
    assert dialog.before.currentText().startswith(r"Desk\ud800top")
    assert r"Desk\ud800top" in dialog.before.toolTip()


def test_live_change_titles_keep_distinct_names_and_original_nodes(qapp):
    model = ChangesModel()
    node = Node("site\udcff", True)
    model.set_rows([compare.FolderChange(node.name, node, 0, 1), compare.FolderChange("old\ud800", None, 3, None),
                    compare.FolderChange("", Node("", True), 3, 1)])
    for row, label in enumerate((r"site\udcff", r"old\ud800")):
        index = model.index(row, 0)
        assert index.data() == index.data(Qt.ItemDataRole.ToolTipRole) == label
        assert index.data(TILE_ROLE).title == label
    assert model.index(0, 0).data(NODE_ROLE) is node and node.path == "site\udcff"
    assert model.index(2, 0).data(Qt.ItemDataRole.ToolTipRole) is None


def test_long_label_tooltips_follow_pair_and_escape_markup(qapp, open_dialog, scans):
    scans[1] = replace(scans[1], label="<b>" + "Today" * 15)
    d = open_dialog(scans)
    assert d.before.currentText() in d.before.toolTip()
    assert "&lt;b&gt;" in d.after.toolTip() and "9,600 B" in d.after.toolTip() and "2026" in d.after.toolTip()
    _click(qapp, d, d.swap)
    assert "&lt;b&gt;" in d.before.toolTip() and d.after.currentText() in d.after.toolTip()


def test_enter_in_a_filter_applies_the_query(qapp, open_dialog, scans):
    d = open_dialog(scans)
    d.show()
    d.path.setFocus()
    d.path.setText("2026")
    QTest.keyClick(d.path, Qt.Key.Key_Return)
    _wait(qapp, lambda: d._current is None)
    assert d.isVisible() and _changes(d) == [("Strasse/2026", 3000)]


def test_filters_reset_and_shared_depth_are_specific_to_selected_pair(qapp, open_dialog, scans):
    scans[2] = replace(scans[2], scan=replace(scans[2].scan, max_depth=1))
    d = open_dialog(scans)
    assert "Strasse/2026" in dict(_changes(d))
    d.breakdown.setChecked(True)
    assert not d.model.rows() and not d.csv.isEnabled()
    _click(qapp, d, d.apply)
    assert _changes(d)[:3] == [("Strasse/2026", 3000), ("Strasse", -2500), (r"literal\name", 100)]
    d.path.setText("sTraße")
    d.minimum.setText("2.25")
    d.units.setCurrentText("KiB")
    d.kind.setCurrentIndex(d.kind.findData("shrink"))
    _click(qapp, d, d.apply)
    assert _changes(d) == [("Strasse", -2500)] and format_change(600) in d.summary.text()
    d.minimum.setText("2.5")
    _click(qapp, d, d.apply)
    assert not d.model.rows() and not d.csv.isEnabled()
    d.minimum.setText("0.1")
    assert not d.apply.isEnabled() and d.status.text() == tr("search_range_size_error")
    _click(qapp, d, d.reset)
    assert d.model.rowCount() == 6 and not d.breakdown.isChecked()
    assert d.depth.value() == -1 and not d.minimum.text() and not d.path.text() and d.kind.currentData() == "all"
    d.depth.setValue(0)
    _click(qapp, d, d.apply)
    assert _changes(d) == [("", 600)]
    d.depth.setValue(5)
    d.after.setCurrentIndex(2)
    _click(qapp, d, d.apply)
    assert "Strasse/2026" not in dict(_changes(d))
    assert tr("changes_depth", depth="1") in d.summary.text()


@pytest.mark.parametrize(("options", "reason"), [({"partial": True}, "saved_incomplete"),
                                                ({"root": None}, "saved_scope")])
def test_cannot_compare_partial_or_mixed_scans_but_can_select_another_pair(qapp, open_dialog, scans, options, reason):
    scans[0] = replace(scans[0], scan=replace(scans[0].scan, **options))
    d = open_dialog(scans)
    assert d.status.text() == tr(reason) and not d.model.rows() and not d.summary.text()
    assert not d.csv.isEnabled() and not d.apply.isEnabled()
    d.before.setCurrentIndex(2)
    _click(qapp, d, d.apply)
    assert d.model.rows() and d.csv.isEnabled()


def test_invalid_breakdown_has_no_stale_preview(qapp, open_dialog, scans, tmp_path):
    scans[1] = import_scan(_save(tmp_path / "invalid.json", {"x": (1, {"too much": 10})}))
    d = open_dialog(scans)
    assert d.csv.isEnabled()
    d.breakdown.setChecked(True)
    _click(qapp, d, d.apply)
    assert d.status.text() == tr("saved_totals_error") and not d.model.rows() and not d.csv.isEnabled()


@pytest.mark.parametrize("failure", [ValueError("invalid row"), RuntimeError(), InterruptedError("disk error")])
def test_failed_preview_can_be_retried_without_stale_rows(qapp, open_dialog, scans, monkeypatch, failure):
    d = open_dialog(scans)
    preview = _changes(d)

    def fail(*args, **kwargs):
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr("je_file_tree.gui.saved_changes.collect_changes", fail)
        _click(qapp, d, d.apply)
    assert d.status.text() == tr("compare_error", reason=str(failure) or type(failure).__name__)
    assert not d.model.rows() and not d.csv.isEnabled() and d.apply.isEnabled()
    _click(qapp, d, d.apply)
    assert _changes(d) == preview and d.csv.isEnabled()


@pytest.mark.parametrize("failure", [ValueError("bad conversion"), MemoryError(), InterruptedError("disk error")])
def test_failed_csv_publication_keeps_preview_and_allows_retry(qapp, open_dialog, scans, tmp_path,
                                                              monkeypatch, failure):
    d = open_dialog(scans)
    preview = _changes(d)
    target = tmp_path / "results.csv"
    target.write_bytes(b"previous")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))

    def fail(*args, **kwargs):
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(export, "_publish", fail)
        _click(qapp, d, d.csv)
    assert d.status.text() == tr("export_failed", reason=f"{target}\n{str(failure) or type(failure).__name__}")
    assert target.read_bytes() == b"previous" and not list(tmp_path.glob(".file-tree-*.tmp"))
    assert _changes(d) == preview and d.csv.isEnabled()
    _click(qapp, d, d.csv)
    assert target.read_bytes() != b"previous" and str(target) in d.status.text()


def test_csv_reuses_complete_preview_in_change_order_until_reapplied(qapp, tmp_path, open_dialog, monkeypatch):
    locked = False

    class Folders(dict):
        def items(self):
            if locked:
                raise OSError("folder index revisited")
            return super().items()

    old = import_scan(_save(tmp_path / "first.json", {}))
    new = import_scan(_save(tmp_path / "second.json", {f"item{i}": i for i in range(DEFAULT_ROWS)}))
    entries = [replace(item, scan=replace(item.scan, folders=Folders(item.scan.folders))) for item in (old, new)]
    d = open_dialog(entries)
    d.path.setText("item")
    _click(qapp, d, d.apply)
    assert d.model.rowCount() == DEFAULT_ROWS
    d.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert d.model.rows()[0].path == "item0"
    target = tmp_path / "changes.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    locked = True
    _click(qapp, d, d.csv)
    assert d.status.text() == tr("export_done", count=format_count(DEFAULT_ROWS), path=str(target))
    header = "path,before_bytes,after_bytes,change_bytes\r\n"
    body = "".join(f"item{i},,{i},{i}\r\n" for i in reversed(range(DEFAULT_ROWS)))
    assert target.read_bytes() == (header + body).encode("utf-8-sig")

    _click(qapp, d, d.apply)
    assert not d.csv.isEnabled() and not d.model.rows()
    locked = False
    d.path.setText("item0")
    _click(qapp, d, d.apply)
    _click(qapp, d, d.csv)
    assert target.read_bytes() == (header + "item0,,0,0\r\n").encode("utf-8-sig")


def test_csv_uses_every_match_even_beyond_the_visible_limit(qapp, tmp_path, open_dialog, monkeypatch):
    count = DEFAULT_ROWS + 7
    old = _save(tmp_path / "first.json", {"not requested": 1_000_000})
    new = _save(tmp_path / "second.json", {f"small{i}": i for i in range(count)})
    d = open_dialog([import_scan(old), import_scan(new)])
    d.kind.setCurrentIndex(d.kind.findData("added"))
    d.path.setText("small")
    _click(qapp, d, d.apply)
    assert d.model.rowCount() == DEFAULT_ROWS
    assert format_count(count) in d.status.text() and format_count(DEFAULT_ROWS) in d.status.text()
    d.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    target = tmp_path / "changes.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    _click(qapp, d, d.csv)
    with target.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert len(rows) == count + 1 and rows[1][0] == f"small{count - 1}" and rows[-1] == ["small0", "", "0", "0"]
    assert format_count(count) in d.status.text() and target.name in d.status.text()


def test_saved_html_reuses_the_ranked_preview_and_counts_all_matches(qapp, tmp_path, open_dialog, monkeypatch):
    total = DEFAULT_ROWS + 2
    first = _save(tmp_path / "one.json", {})
    second = _save(tmp_path / "two.json", {f"row{i}": i for i in range(total)})
    d = open_dialog([import_scan(first), import_scan(second)])
    d.path.setText("row")
    assert not d.html.isEnabled()
    _click(qapp, d, d.apply)
    d.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    target = tmp_path / "preview.html"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    with monkeypatch.context() as scoped:
        scoped.setattr("je_file_tree.gui.saved_changes.iter_saved_changes",
                       lambda *_args, **_kwargs: pytest.fail("HTML repeated the comparison"))
        _click(qapp, d, d.html)
    text = target.read_text("utf-8")
    assert tr("saved_matches", shown=format_count(DEFAULT_ROWS), count=format_count(total)) in text
    assert text.count('<th scope="row">') == DEFAULT_ROWS
    assert f">row{total - 1}</bdi>" in text and ">row0</bdi>" not in text
    assert tr("export_done", count=format_count(DEFAULT_ROWS), path=str(target)) in d.status.text()
    d.path.setText("no matches")
    _click(qapp, d, d.apply)
    assert d.html.isEnabled() and not d.csv.isEnabled()
    _click(qapp, d, d.html)
    assert tr("delta_empty") in target.read_text("utf-8")


def test_shared_html_uses_current_preview_but_keeps_the_filter_private(qapp, open_dialog, scans, tmp_path, monkeypatch):
    dialog = open_dialog(scans)
    dialog.path.setText("sTrAsSe")
    _click(qapp, dialog, dialog.apply)
    asked = []

    def choose(_parent, title, name, _filter):
        asked.append((title, name))
        return str(tmp_path / name), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    monkeypatch.setattr("je_file_tree.gui.saved_changes.iter_saved_changes",
                        lambda *_args, **_kwargs: pytest.fail("shared HTML repeated the comparison"))
    dialog.html.shared.trigger()
    _wait(qapp, lambda: dialog._current is None)
    page = (tmp_path / "changes-shared.html").read_text("utf-8")
    assert tr("delta_shared_note") in page and tr("delta_hidden") in page
    assert "strasse" not in page.casefold() and tmp_path.name not in page
    assert page.count('<th scope="row">') == dialog.model.rowCount() > 0
    assert dialog.path.text() == "sTrAsSe"
    assert asked == [(tr("delta_save_shared"), "changes-shared.html")]


@pytest.mark.parametrize("shared", [False, True])
def test_html_protects_even_an_unselected_scan(qapp, open_dialog, scans, tmp_path, monkeypatch, shared):
    d = open_dialog(scans)
    source = tmp_path / "Other.json"
    previous = source.read_bytes()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(source), ""))
    if shared:
        d.html.shared.trigger()
        _wait(qapp, lambda: d._current is None)
    else:
        _click(qapp, d, d.html)
    assert d.status.text() == tr("overview_scans_output") and source.read_bytes() == previous
    assert d.html.isEnabled() and d.model.rowCount()


def test_csv_protects_even_an_unselected_input_and_keeps_preview_on_error(qapp, open_dialog, scans, tmp_path,
                                                                           monkeypatch):
    target = tmp_path / "Other.json"
    original = target.read_bytes()
    d = open_dialog(scans)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    _click(qapp, d, d.csv)
    assert d.status.text() == tr("overview_scans_output") and target.read_bytes() == original
    target = tmp_path / "missing" / "report.csv"
    _click(qapp, d, d.csv)
    assert "report.csv" in d.status.text() and d.model.rows() and d.csv.isEnabled()


def test_csv_protects_an_unselected_scan_moved_while_writing(qapp, open_dialog, scans, tmp_path, monkeypatch):
    source, target = tmp_path / "Other.json", tmp_path / "result.csv"
    original = source.read_bytes()
    d = open_dialog(scans)
    format_cell = export.spreadsheet_text

    def relocate(text):
        if source.exists():
            source.rename(target)
        return format_cell(text)

    monkeypatch.setattr(export, "spreadsheet_text", relocate)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    _click(qapp, d, d.csv)
    assert target.read_bytes() == original and d.status.text() == tr("overview_scans_output")
    assert d.model.rows() and d.csv.isEnabled() and not list(tmp_path.glob(".file-tree-*.tmp"))


def test_csv_protects_an_alias_of_a_detached_input(qapp, open_dialog, scans, tmp_path, monkeypatch):
    source, alias = tmp_path / "Other.json", tmp_path / "alias.csv"
    try:
        alias.hardlink_to(source)
    except OSError as error:
        pytest.skip(f"Hard links unavailable: {error}")
    moved = source.rename(tmp_path / "offline.json")
    d = open_dialog(scans)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(alias), ""))
    _click(qapp, d, d.csv)
    assert d.status.text() == tr("overview_scans_output") and alias.samefile(moved)


def test_cancel_export_keeps_previous_file_and_allows_retry(qapp, open_dialog, scans, tmp_path, monkeypatch):
    d = open_dialog(scans)
    target = tmp_path / "report.csv"
    target.write_bytes(b"original")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    started, release = threading.Event(), threading.Event()
    original = export.spreadsheet_text

    def pause(value):
        started.set()
        release.wait(10)
        return original(value)

    monkeypatch.setattr(export, "spreadsheet_text", pause)
    d.csv.click()
    try:
        _wait(qapp, started.is_set)
        assert not d.csv.isEnabled() and not d.apply.isEnabled()
        d.stop.click()
        assert not d.stop.isEnabled()
    finally:
        release.set()
    _wait(qapp, lambda: d._current is None)
    assert target.read_bytes() == b"original" and not list(tmp_path.glob(".file-tree-*.tmp"))
    assert d.status.text() == tr("saved_stopped") and d.csv.isEnabled()
    _click(qapp, d, d.csv)
    assert target.read_bytes() != b"original"


def test_stop_after_csv_publication_still_reports_success(qapp, open_dialog, scans, tmp_path, monkeypatch):
    d = open_dialog(scans)
    target = tmp_path / "complete.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    published, release = threading.Event(), threading.Event()
    original = export.export_changes_csv

    def wait_after_save(*args, **kwargs):
        result = original(*args, **kwargs)
        published.set()
        release.wait(10)
        return result

    monkeypatch.setattr(export, "export_changes_csv", wait_after_save)
    d.csv.click()
    try:
        _wait(qapp, published.is_set)
        d.stop.click()
    finally:
        release.set()
    _wait(qapp, lambda: d._current is None)
    assert tr("export_done", count="6", path=str(target)) == d.status.text()


@pytest.mark.parametrize("close", [False, True])
def test_stop_and_close_while_comparing_leave_no_results_or_active_work(qapp, open_dialog, scans, monkeypatch, close):
    d = open_dialog(scans)
    d.show()
    started, release = threading.Event(), threading.Event()

    def pause():
        started.set()
        release.wait(10)

    monkeypatch.setattr(compare, "give_way", pause)
    d.path.setText("strasse")
    d.apply.click()
    try:
        _wait(qapp, started.is_set)
        if close:
            d.reject()
            assert not d.isEnabled()
        else:
            d.stop.click()
        assert not d.model.rows() and not d.csv.isEnabled()
    finally:
        release.set()
    _wait(qapp, lambda: d._current is None and (not close or not d.isVisible()))
    assert not d.model.rows()
    if not close:
        _click(qapp, d, d.apply)
        assert d.model.rowCount() == 2
