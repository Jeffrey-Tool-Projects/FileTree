"""Saved scans of several computers are compared as numbers; they never become entries that can be acted on."""

import csv
import json
import os
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox, QFileDialog, QHeaderView, QInputDialog

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit pytest fixture re-export
from je_file_tree.core import compare, export, scan_overview as module
from je_file_tree.core.compare import SavedScanError
from je_file_tree.core.export import JSON_FORMAT, export_json
from je_file_tree.core.node import Node
from je_file_tree.core.report import ReportCancelledError
from je_file_tree.core.scanner import scan
from je_file_tree.core.scan_overview import MAX_LABEL, MAX_SCANS, import_scan, overview, unique_label
from je_file_tree.gui import i18n, scan_overview, window_dialogs
from je_file_tree.gui.list_transfer import ListCapture
from je_file_tree.gui.scan_overview import ScanOverviewDialog
from je_file_tree.gui.text_size import text_size_controller


def _save(path, folders: dict, root="C:\\", saved="2026-11-01T10:00:00"):
    """A saved scan with ``{name: size or (size, children)}``."""
    def nested(entries):
        return [{"name": name, "size": value[0] if isinstance(value, tuple) else value,
                 "children": nested(value[1]) if isinstance(value, tuple) else []} for name, value in entries.items()]
    total = sum(value[0] if isinstance(value, tuple) else value for value in folders.values())
    path.write_text(json.dumps({"format": JSON_FORMAT, "saved": saved,
                                "root": {"name": root, "size": total, "children": nested(folders)}}), encoding="utf-8")
    return path


@pytest.fixture
def files(tmp_path):
    return (_save(tmp_path / "Desk.json", {"Users": (90, {"me": (80, {"Downloads": 70})}), "Windows": 40}),
            _save(tmp_path / "Laptop.json", {"Users": (30, {"me": 20}), "Games": 500}, root="D:\\"))


def test_folders_share_rows_by_relative_path(files):
    result = overview([import_scan(file) for file in files], depth=2)
    rows = {row.path: (row.sizes, row.spread) for row in result.rows}
    assert rows == {"": ((130, 530), 400), "Games": ((None, 500), 500), "Users": ((90, 30), 60),
                    "Users/me": ((80, 20), 60), "Windows": ((40, None), 40)}
    assert [row.path for row in result.rows][:2] == ["", "Games"] and result.count == 5
    assert [scan.label for scan in result.scans] == ["Desk", "Laptop"]
    assert overview(result.scans, depth=3).count == 6 and len(overview(result.scans, limit=2).rows) == 2
    assert overview(result.scans, depth=0).count == 1


def test_limited_overview_breaks_size_ties_by_path_and_counts_all_folders(tmp_path):
    desk = _save(tmp_path / "desk.json", {"Zulu": 50, "alpha": 50, "small": 1})
    laptop = _save(tmp_path / "laptop.json", {"Beta": 50, "small": 5})
    partial = _save(tmp_path / "partial.json", {"alpha": 900, "Beta": 10})
    document = json.loads(partial.read_text(encoding="utf-8"))
    document["root"]["children"][0]["error"] = "unreadable"
    partial.write_text(json.dumps(document), encoding="utf-8")

    result = overview([import_scan(file) for file in (desk, laptop, partial)], limit=3)
    assert result.count == 5
    assert [(row.path, row.sizes, row.unknown_columns, row.spread) for row in result.rows] == [
        ("", (101, 55, None), (2,), None),
        ("alpha", (50, None, None), (2,), None),
        ("Beta", (None, 50, 10), (), 50),
    ]


def test_overview_keeps_first_visible_spelling_and_input_order_for_ties():
    first = module.ImportedScan("First", compare.SavedScan("first", "", {
        "DATA": compare.SavedFolder("DATA", 50, 2),
        "data": compare.SavedFolder("data", 50, 1),
    }))
    second = module.ImportedScan("Second", compare.SavedScan("second", "", {
        "DATA": compare.SavedFolder("Data", 50, 1),
        "skipped": compare.SavedFolder("skipped", 900, 1),
    }, partial=True, omissions=frozenset({"skipped"})))

    result = overview([first, second, first], depth=1, limit=2)
    assert result.count == 3
    assert [(row.path, row.sizes) for row in result.rows] == [
        ("data", (50, None, 50)),
        ("Data", (50, 50, 50)),
    ]


def test_cancelling_during_duplicate_names_stops_reading(files):
    cancel = threading.Event()
    first = import_scan(files[0])

    class RepeatedFolders(dict):
        def items(self):
            cancel.set()
            yield "", self[""]
            pytest.fail("kept reading after cancellation")

    repeated = replace(first, scan=replace(first.scan, folders=RepeatedFolders(first.scan.folders)))
    assert overview([first, repeated], cancel=cancel) is None


def test_cancelling_during_the_last_row_discards_the_overview(files, monkeypatch):
    cancel = threading.Event()
    knows = compare.SavedScan.knows
    missing = module.ImportedScan("Missing", compare.SavedScan("folder", "", {}))

    def stop(scan, key):
        if scan is missing.scan:
            cancel.set()
        return knows(scan, key)

    monkeypatch.setattr(compare.SavedScan, "knows", stop)
    assert overview([import_scan(files[0]), missing], depth=0, limit=1, cancel=cancel) is None


def test_combined_sources_take_one_level_regardless_of_path_length(tmp_path):
    root = Node("", True)
    source = Node("/mnt/my/drive", True, parent=root)
    source.children = [Node("work", True, parent=source)]
    root.children = [source]
    target = tmp_path / "combined.json"
    export_json(root, target)
    scans = [import_scan(target)]
    assert {row.path for row in overview(scans, depth=1).rows} == {"", source.name}
    assert overview(scans, depth=2).count == 3


def test_overview_shows_only_shared_levels_and_recovers_after_removal(dialog, qapp, sample_tree, tmp_path):
    root = scan(sample_tree).root
    full, short = tmp_path / "full.json", tmp_path / "short.json"
    export_json(root, full)
    export_json(root, short, 1)
    dialog.add_files([str(full), str(short)])
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.table.model().rowCount() == 3
    assert i18n.tr("changes_depth", depth="1") in dialog.status.text()
    dialog.list.setCurrentRow(1)
    dialog._remove()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.table.model().rowCount() == 4
    assert i18n.tr("changes_depth", depth="1") not in dialog.status.text()


def test_limits_cancellation_and_labels(files):
    scans = [import_scan(file) for file in files]
    cancel = threading.Event()
    cancel.set()
    assert overview(scans, cancel=cancel) is None
    for bad in ([], scans * MAX_SCANS):
        with pytest.raises(ValueError):
            overview(bad)
    assert unique_label("PC", ["PC", "PC (2)"]) == "PC (3)" and unique_label(" a \n b ", []) == "a b"
    assert unique_label("", []) == "scan" and len(unique_label("x" * 500, [])) == MAX_LABEL


@pytest.mark.parametrize("text", ["", "{}", '{"format": "other"}', pytest.param("[" * 100_000, id="deep-array"),
                                  '{"format": "file-tree/1", "root": 5}'])
def test_other_files_are_refused(tmp_path, text):
    path = tmp_path / "bad.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SavedScanError):
        import_scan(path)


def test_oversized_files_are_refused_before_reading(files, monkeypatch):
    monkeypatch.setattr(module, "MAX_BYTES", 10)
    monkeypatch.setattr(module, "load_saved", lambda _path: pytest.fail("not read"))
    with pytest.raises(SavedScanError):
        import_scan(files[0])


def test_import_rechecks_size_if_the_file_grows_after_listing(tmp_path, monkeypatch):
    path = _save(tmp_path / "data.json", {"photos": 1024})
    listed = path.stat()
    monkeypatch.setattr(module, "MAX_BYTES", listed.st_size)
    assert import_scan(path).scan.size == 1024
    real_stat = Path.stat

    def stale_size(file, *args, **kwargs):
        return listed if file == path else real_stat(file, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stale_size)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(" ")
    with pytest.raises(SavedScanError, match="large"):
        import_scan(path)


def test_import_refuses_the_wrong_file_identity_when_a_scan_is_replaced(files, monkeypatch):
    original = module.load_saved

    def swap(path, **kwargs):
        os.replace(files[1], path)
        return original(path, **kwargs)

    monkeypatch.setattr(module, "load_saved", swap)
    with pytest.raises(SavedScanError, match="replaced"):
        import_scan(files[0])


@pytest.fixture
def dialog(qapp):
    made = ScanOverviewDialog("B")
    yield made
    made.reject()
    made.deleteLater()


def _send_scan_drop(qapp, target, urls, actions=Qt.DropAction.CopyAction | Qt.DropAction.MoveAction):
    mime = QMimeData()
    mime.setUrls(urls)
    accepted = []
    for kind in (QDragEnterEvent, QDragMoveEvent, QDropEvent):
        event = kind(QPointF(3, 3), actions, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
        qapp.sendEvent(target, event)
        accepted.append(event.dropAction() if event.isAccepted() else None)
    return accepted


@pytest.mark.parametrize("surface", ["table", "list"])
def test_dropped_scans_always_use_copy_and_keep_the_selection_order(dialog, qapp, files, tmp_path, surface):
    first = _save(tmp_path / "相片 #1 + 25%.JSON", {"Users": 42})
    chosen = [first, files[1], first]
    originals = [p.read_bytes() for p in chosen]
    dialog.show()
    urls = [QUrl.fromLocalFile(str(p)) for p in chosen]
    assert _send_scan_drop(qapp, getattr(dialog, surface).viewport(), urls) == [Qt.DropAction.CopyAction] * 3
    _wait(qapp, lambda: dialog._current is None)
    assert [s.label for s in dialog._scans] == [first.stem, "Laptop", f"{first.stem} (2)"]
    assert [p.read_bytes() for p in chosen] == originals


def test_move_only_or_mixed_drops_leave_the_whole_selection_out(dialog, qapp, files, monkeypatch):
    submitted = []
    monkeypatch.setattr(dialog, "add_files", submitted.append)
    dialog.show()
    scan = QUrl.fromLocalFile(str(files[0]))
    assert _send_scan_drop(qapp, dialog, [scan], Qt.DropAction.MoveAction) == [None] * 3
    for url in ("file:relative.json", "file://host/share/a.json", "file:////host/share/a.json",
                "webdavs:///C:/share/a.json", "https://example.invalid/a.json", "file:///C:/a%00b.json",
                scan.toString() + "#fragment", scan.toString() + "?query", scan.toString() + ".txt"):
        assert _send_scan_drop(qapp, dialog, [scan, QUrl(url)]) == [None] * 3, url
    assert not submitted


def test_drop_rechecks_the_add_action_and_source(dialog, qapp, files, tmp_path, monkeypatch):
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(files[1]))])
    args = QPointF(3, 3), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    entered = QDragEnterEvent(*args)
    dialog.dragEnterEvent(entered)
    assert entered.isAccepted()

    def rejected(source=None):
        event = QDropEvent(*args)
        event.source = lambda: source
        dialog.dropEvent(event)
        assert not event.isAccepted()

    rejected(dialog.table)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "report.csv"), ""))
    dialog.csv.click()
    rejected()
    _wait(qapp, lambda: dialog._current is None)
    dialog.add_files([str(files[0])] * (MAX_SCANS - 1))
    rejected()
    _wait(qapp, lambda: dialog._current is None)
    assert len(dialog._scans) == MAX_SCANS
    rejected()


def _check_comparison_navigation(table, qapp):
    """Tab in either direction and back without changing the row chosen with the arrows."""
    window = table.window()
    table.setFocus()
    qapp.processEvents()
    assert window.focusWidget() is table
    table.setCurrentIndex(table.model().index(0, 0))
    QTest.keyClick(table, Qt.Key.Key_Down)
    selected = table.currentIndex()
    assert selected.row() == 1
    plain, shift = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier
    for leave, back in ((plain, shift), (shift, plain)):
        QTest.keyClick(table, Qt.Key.Key_Tab, leave)
        target = window.focusWidget()
        assert target is not None and target is not table and not table.isAncestorOf(target)
        assert target.isVisible() and target.isEnabled()
        QTest.keyClick(target, Qt.Key.Key_Tab, back)
        assert window.focusWidget() is table
        assert table.currentIndex() == selected
        assert table.selectionModel().selectedRows() == [selected]
    QTest.keyClick(table, Qt.Key.Key_Up)
    assert table.currentIndex().row() == 0


def _check_status_navigation(dialog, action, qapp):
    dialog.resize(760, 560)
    dialog.show()
    dialog.table.setFocus()
    qapp.processEvents()
    size = dialog.size()
    message = "<b>report</b> & " + "a" * 500 + "\nlast line"
    status = dialog.status
    status.setText(message)
    qapp.processEvents()
    assert dialog.size() == size and dialog.focusWidget() is dialog.table
    QTest.keyClick(dialog.table, Qt.Key.Key_Tab)
    assert dialog.focusWidget() is action
    close = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Close)
    close.setFocus()
    QTest.keyClick(close, Qt.Key.Key_Tab)
    assert dialog.focusWidget() is status
    assert status.isReadOnly() and status.accessibleName() and not status.acceptDrops()
    assert status.text() == message
    assert status.horizontalScrollBar().maximum() == 0
    status.moveCursor(QTextCursor.MoveOperation.End)
    qapp.processEvents()
    assert status.verticalScrollBar().value() > 0 and status.viewport().rect().intersects(status.cursorRect())
    QTest.keyClick(status, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert status.textCursor().selection().toPlainText() == message
    status.setText("retry\n" + message)
    assert status.verticalScrollBar().value() == 0 and not status.textCursor().hasSelection()
    QTest.keyClick(status, Qt.Key.Key_Tab)
    assert dialog.focusWidget() is not status


def test_overview_status_wraps_and_preserves_keyboard_order(dialog, qapp, files):
    dialog.add_files(list(map(str, files)))
    _wait(qapp, lambda: dialog._current is None)
    _check_status_navigation(dialog, dialog.changes, qapp)


def test_import_warnings_precede_the_overview_without_losing_details(dialog, qapp, files, tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{}", encoding="utf-8")
    dialog.add_files([*map(str, files), str(files[0]), *([str(broken)] * MAX_SCANS)])
    _wait(qapp, lambda: dialog._current is None)
    dialog.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    text = dialog.status.text()
    summary = i18n.tr("overview_scans_summary", shown="5", count="5")
    assert text.index(i18n.tr("overview_scans_limit", limit=str(MAX_SCANS))) < text.index(summary)
    assert text.index(i18n.tr("overview_scans_failed")) < text.index(summary)
    assert text.count(broken.name) == MAX_SCANS - 3


def test_overview_table_keyboard_navigation(dialog, qapp, files):
    dialog.add_files([str(file) for file in files])
    _wait(qapp, lambda: dialog._current is None)
    dialog.show()
    _check_comparison_navigation(dialog.table, qapp)


def test_row_numbers_identify_the_folder_after_sorting_and_scrolling(dialog, qapp, files):
    dialog.show()
    dialog.add_files([str(file) for file in files] * (MAX_SCANS // 2))
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table
    model = table.model()
    table.horizontalScrollBar().setValue(table.horizontalScrollBar().maximum())
    assert table.columnViewportPosition(0) + table.columnWidth(0) <= 0
    for order in (Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder):
        table.sortByColumn(1, order)
        for row in range(model.rowCount()):
            assert model.headerData(row, Qt.Orientation.Vertical) == str(row + 1)
            tip = model.headerData(row, Qt.Orientation.Vertical, Qt.ItemDataRole.ToolTipRole)
            assert tip == model.index(row, 0).data()


@pytest.fixture
def large_overview(qapp, closed_windows_gone):
    controller = text_size_controller()
    previous = controller.choice
    controller.apply(200)
    dialog = ScanOverviewDialog("auto")
    dialog.resize(960, 640)
    dialog.show()
    try:
        yield dialog
    finally:
        dialog.reject()
        dialog.deleteLater()
        controller.apply(previous)


def test_overview_actions_leave_room_for_a_row_when_text_grows(large_overview, qapp, files):
    dialog = large_overview
    dialog.add_files([str(files[0])] * MAX_SCANS)
    _wait(qapp, lambda: dialog._current is None)
    dialog.resize(780, 560)
    for percent in (100, 200):
        text_size_controller().apply(percent)
        qapp.processEvents()
        assert dialog.rename.y() == dialog.remove.y()
        assert dialog.list.height() == dialog.depth.geometry().bottom() - dialog.add.y() + 1
        assert dialog.table.viewport().height() >= dialog.table.rowHeight(0)


def test_overview_keeps_distinct_folder_and_scan_name_endings(large_overview, qapp, tmp_path):
    from test_saved_changes import _painted_text

    dialog = large_overview
    names = ["Summer holidays " * 10 + suffix for suffix in ("Trips", "Music")]
    labels = ["Shared workstation backups " + day for day in ("Monday", "Friday")]
    paths = [_save(tmp_path / f"{label}.json", dict.fromkeys(names, 1_073_640_000)) for label in labels]
    dialog.add_files([str(path) for path in paths])
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table
    model = table.model()
    for row in (1, 2):
        folder = model.index(row, 0)
        assert folder.data(Qt.ItemDataRole.ToolTipRole) in names
        assert _painted_text(table, folder).endswith(folder.data()[-5:])
        amount = model.index(row, 1)
        assert _painted_text(table, amount) == amount.data()
    header = table.horizontalHeader()
    assert header.textElideMode() == Qt.TextElideMode.ElideLeft
    tips = [model.headerData(i, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) for i in (1, 2)]
    assert tips == labels


def test_narrowing_the_overview_leaves_room_for_the_first_amount(large_overview, qapp, files):
    dialog = large_overview
    dialog.add_files([str(files[0])] * 5)
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table
    dialog.resize(6 * table.columnWidth(1) + 1400, dialog.height())
    qapp.processEvents()
    assert table.horizontalScrollBar().maximum() == 0
    dialog.resize(960, dialog.height())
    qapp.processEvents()
    assert table.horizontalScrollBar().maximum() > 0
    assert table.columnWidth(0) + table.columnWidth(1) <= table.viewport().width()


def test_overview_amount_widths_scale_and_keep_user_adjustments(large_overview, qapp, files):
    dialog = large_overview
    table = dialog.table
    desk, laptop = map(str, files)
    dialog.add_files([desk])
    _wait(qapp, lambda: dialog._current is None)
    minimum = table.fontMetrics().horizontalAdvance("1,023.9 MB")
    assert table.columnWidth(1) >= minimum
    adjusted = table.columnWidth(1) + 12
    table.setColumnWidth(1, adjusted)
    dialog.add_files([laptop] * (MAX_SCANS - 1))
    _wait(qapp, lambda: dialog._current is None)
    dialog.depth.setValue(3)
    _wait(qapp, lambda: dialog._current is None)
    for column in range(1, MAX_SCANS + 2):
        assert table.horizontalHeader().sectionResizeMode(column) == QHeaderView.ResizeMode.Interactive
        assert table.columnWidth(column) >= minimum
    assert table.columnWidth(1) == adjusted
    text_size_controller().apply(100)
    assert table.columnWidth(1) == round(adjusted / 2)
    text_size_controller().apply(200)
    assert table.columnWidth(1) == adjusted


def test_sort_follows_the_same_scan_through_rename_and_removals(dialog, qapp, files, monkeypatch):
    desk, laptop = map(str, files)
    dialog.add_files([desk, desk, laptop])
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table
    header = table.horizontalHeader()
    table.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    dialog.list.setCurrentRow(1)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("Office", True))
    dialog.rename.click()
    _wait(qapp, lambda: dialog._current is None)
    assert header.sortIndicatorSection() == 2
    assert table.model().index(0, 0).data() == "Games"
    dialog.list.setCurrentRow(0)
    dialog.remove.click()
    _wait(qapp, lambda: dialog._current is None)
    assert header.sortIndicatorSection() == 1
    assert table.model().headerData(1, Qt.Orientation.Horizontal) == "Office"
    assert table.model().index(0, 0).data() == "Games"
    dialog.list.setCurrentRow(0)
    dialog.remove.click()
    _wait(qapp, lambda: dialog._current is None)
    assert header.sortIndicatorSection() == -1
    assert table.model().index(0, 0).data() == i18n.tr("overview_scans_total")


def test_sort_by_difference_survives_changed_columns_and_depth(dialog, qapp, files):
    desk, laptop = map(str, files)
    dialog.add_files([desk, laptop])
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table
    table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
    dialog.add_files([desk])
    _wait(qapp, lambda: dialog._current is None)
    assert table.horizontalHeader().sortIndicatorSection() == 4
    assert table.model().index(0, 0).data() == "Games"
    dialog.depth.setValue(3)
    _wait(qapp, lambda: dialog._current is None)
    assert table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
    assert table.model().index(2, 0).data() == "Users/me/Downloads"


def test_unpaired_surrogates_remain_distinct_without_changing_path_order(dialog, qapp, tmp_path):
    names = ["Spot", "Sp\ud800ot", "Sp🌳ot", "Sp\udcffot"]
    path = _save(tmp_path / "Desk.json", dict.fromkeys(reversed(names), 1))
    dialog.add_files([str(path)])
    _wait(qapp, lambda: dialog._current is None)
    dialog.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    model = dialog.table.model()
    indexes = [model.index(i, 0) for i, row in enumerate(model.rows()) if row.path]
    assert [model.row_at(i.row()).path for i in indexes] == names
    expected = ["Spot", r"Sp\ud800ot", "Sp🌳ot", r"Sp\udcffot"]
    assert [i.data() for i in indexes] == expected
    assert [i.data(Qt.ItemDataRole.ToolTipRole) for i in indexes] == expected


def test_scan_label_and_root_keep_unpaired_surrogates_in_the_original_scan(dialog, qapp, tmp_path, monkeypatch):
    path = _save(tmp_path / "Desk.json", {"Photos": 1}, root="drive\udcff")
    scan = replace(import_scan(path), label="Desk\ud800top")
    monkeypatch.setattr(scan_overview, "import_scan", lambda *_a, **_kw: scan)
    dialog.add_files([str(path)])
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table.model()
    assert table.headerData(1, Qt.Orientation.Horizontal) == r"Desk\ud800top"
    assert table.headerData(1, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) == r"Desk\ud800top"
    assert dialog.list.item(0).text().startswith(r"Desk\ud800top")
    assert dialog.list.item(0).toolTip() == r"drive\udcff"
    dialog.list.setCurrentRow(0)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, text: (text, True))
    dialog.rename.click()
    _wait(qapp, lambda: dialog._current is None)
    assert scan_overview._header(dialog._scans)[1] == scan.label
    assert dialog._scans[0].scan is scan.scan


def test_adjacent_sizes_over_signed_64_bits_sort_exactly(dialog, qapp, tmp_path):
    size = 2**63
    file = _save(tmp_path / "wide.json", {"big": size + 1, "small": size})
    dialog.add_files([str(file)])
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.csv.isEnabled() and dialog.html.isEnabled()
    table = dialog.table
    table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [table.model().index(i, 0).data() for i in (0, 1)] == ["small", "big"]
    assert table.model().index(1, 1).data() == f"{size + 1:,} B"


def test_sorting_does_not_format_every_size(dialog, qapp, tmp_path, monkeypatch):
    file = _save(tmp_path / "Desk.json", {f"Folder {i}": i for i in range(500)})
    formatted = set()
    original = scan_overview._size_text

    def record(line, *args):
        formatted.add(line.path)
        return original(line, *args)

    monkeypatch.setattr(scan_overview, "_size_text", record)
    dialog.add_files([str(file)])
    _wait(qapp, lambda: dialog._current is None)
    dialog.table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    model = dialog.table.model()
    assert len(formatted) < model.rowCount() == 501
    assert model.headerData(0, Qt.Orientation.Vertical) == "1"
    assert model.headerData(1, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) == "Desk"
    assert model.index(499, 0).data(Qt.ItemDataRole.ToolTipRole) == "Folder 499"
    assert model.index(499, 1).data() == "499 B"
    assert "Folder 499" in formatted


def test_capture_formats_sorted_rows_without_reading_display_cells(dialog, qapp, files, monkeypatch):
    reads = []

    class Counted(scan_overview._OverviewModel):
        def data(self, index, role=Qt.ItemDataRole.DisplayRole):
            if role == Qt.ItemDataRole.DisplayRole:
                reads.append((index.row(), index.column()))
            return super().data(index, role)

    monkeypatch.setattr(scan_overview, "_OverviewModel", Counted)
    dialog.add_files([str(path) for path in files] * (MAX_SCANS // 2))
    _wait(qapp, lambda: dialog._current is None)
    table = dialog.table
    table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    table.selectAll()
    model = table.model()
    header = tuple(model.headerData(i, Qt.Orientation.Horizontal) for i in range(model.columnCount()))
    expected = [[model.index(i, j).data() for j in range(model.columnCount())] for i in range(model.rowCount())]
    assert reads and expected[0][0] == "Games"
    reads.clear()
    capture = ListCapture(table, table, selected=True)
    ready = []
    capture.ready.connect(lambda titles, rows: ready.append((titles, rows)))
    capture.start()
    _wait(qapp, lambda: bool(ready))
    assert ready == [(header, expected)]
    assert not reads


def test_changes_button_compares_the_loaded_scans_without_reopening_files(dialog, qapp, files, monkeypatch):
    assert not dialog.changes.isEnabled()
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    assert not dialog.changes.isEnabled()
    dialog.add_files([str(files[1])])
    assert not dialog.changes.isEnabled()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.changes.isEnabled()
    for file in files:
        file.rename(file.with_suffix(".offline"))
    opened = []

    def show(changes):
        _wait(qapp, lambda: changes._current is None)
        opened.append([(row.path, row.change) for row in changes.model.rows()])
        return changes.reject()

    monkeypatch.setattr("je_file_tree.gui.scan_overview.SavedChangesDialog.exec", show)
    dialog.changes.click()
    assert opened == [[("Games", 500), ("", 400), ("Users/me/Downloads", -70), ("Users", -60),
                       ("Users/me", -60), ("Windows", -40)]]
    dialog.list.setCurrentRow(0)
    dialog.remove.click()
    _wait(qapp, lambda: dialog._current is None)
    assert not dialog.changes.isEnabled()


def test_add_rename_remove_and_sort(dialog, qapp, files, tmp_path, monkeypatch):
    broken = tmp_path / "broken.json"
    broken.write_text("no", encoding="utf-8")
    assert not dialog.csv.isEnabled()
    dialog.add_files([str(files[0]), str(broken), str(files[1])])
    _wait(qapp, lambda: dialog._current is None)
    model = dialog.table.model()
    assert model.columnCount() == 4 and model.rowCount() == 5 and dialog.list.count() == 2
    assert "broken.json" in dialog.status.text() and dialog.csv.isEnabled()
    dialog.table.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    assert model.index(0, 2).data() == "—"  # numbers sort as numbers, unknown first
    assert model.index(4, 2).data().startswith("530")
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    assert [scan.label for scan in dialog._scans] == ["Desk", "Laptop", "Desk (2)"]
    dialog.list.setCurrentRow(2)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("Laptop", True))
    dialog._rename()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog._scans[2].label == dialog.table.model().headerData(3, Qt.Orientation.Horizontal) == "Laptop (2)"
    for _ in range(3):
        dialog.list.setCurrentRow(0)
        dialog._remove()
        _wait(qapp, lambda: dialog._current is None)
    assert dialog._scans == [] and dialog.table.model().rowCount() == 0 and not dialog.csv.isEnabled()
    assert dialog.status.text() == i18n.tr("overview_scans_empty")


def test_failed_import_names_the_file_and_keeps_reading(dialog, qapp, files, tmp_path, monkeypatch):
    broken = str(tmp_path / "broken.json")

    def read(file, **kwargs):
        if file == broken:
            raise RuntimeError("index failed")
        return import_scan(file, **kwargs)

    monkeypatch.setattr(scan_overview, "import_scan", read)
    dialog.add_files([str(files[0]), broken, str(files[1])])
    _wait(qapp, lambda: dialog._current is None)
    assert [scan.label for scan in dialog._scans] == ["Desk", "Laptop"]
    assert "broken.json: index failed" in dialog.status.text()
    assert dialog.table.model().rowCount() and dialog.csv.isEnabled() and dialog.changes.isEnabled()


def test_failed_overview_keeps_scans_but_clears_old_rows_until_retry(dialog, qapp, files, monkeypatch):
    dialog.add_files([str(file) for file in files])
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.table.model().rowCount() and dialog.csv.isEnabled()

    def fail(*args, **kwargs):
        raise MemoryError

    with monkeypatch.context() as patch:
        patch.setattr(scan_overview, "overview", fail)
        dialog.depth.setValue(3)
        _wait(qapp, lambda: dialog._current is None)
    assert dialog.status.text() == i18n.tr("compare_error", reason="MemoryError")
    assert dialog.list.count() == 2 and dialog.changes.isEnabled()
    assert not dialog.table.model().rowCount() and not dialog.csv.isEnabled() and not dialog.html.isEnabled()
    dialog.list.setCurrentRow(1)
    dialog.remove.click()
    dialog.stop.click()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.depth.value() == 3 and len(dialog._scans) == 2
    assert dialog.changes.isEnabled() and not dialog.csv.isEnabled()
    dialog.depth.setValue(4)
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.table.model().rowCount() and dialog.csv.isEnabled() and dialog.html.isEnabled()


def test_depth_changes_and_quick_additions_keep_every_file(dialog, qapp, files):
    dialog.add_files([str(files[0])])
    dialog.add_files([str(files[1])])  # before the first is read
    _wait(qapp, lambda: dialog._current is None)
    assert [scan.label for scan in dialog._scans] == ["Desk", "Laptop"]
    dialog.depth.setValue(3)
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.table.model().rowCount() == 6


def test_additions_during_import_keep_the_first_file_and_protect_its_identity(
        dialog, qapp, files, tmp_path, monkeypatch):
    first, second = map(str, files)
    original = files[0].read_bytes()
    entered, release = threading.Event(), threading.Event()
    reads = []

    def read(file, **kwargs):
        reads.append(file)
        if file == second and not entered.is_set():
            entered.set()
            release.wait(10)
        return import_scan(file, **kwargs)

    monkeypatch.setattr(scan_overview, "import_scan", read)
    dialog.add_files([first, second])
    try:
        _wait(qapp, entered.is_set)
        moved = files[0].rename(tmp_path / "moved.json")
        dialog.add_files([second])
        for depth in (1, 4, 3):
            dialog.depth.setValue(depth)
        workers = len(dialog._running)
    finally:
        release.set()
    _wait(qapp, lambda: dialog._current is None)
    assert [scan.label for scan in dialog._scans] == ["Desk", "Laptop", "Laptop (2)"]
    assert dialog._overview.depth == 3 and dialog.table.model().rowCount() == 6
    assert reads == [first, second, second] and workers == 1
    told = []
    monkeypatch.setattr(scan_overview.QMessageBox, "warning", lambda *args: told.append(args[2]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(moved), ""))
    dialog.csv.click()
    _wait(qapp, lambda: dialog._current is None)
    assert moved.read_bytes() == original and told == [i18n.tr("overview_scans_output")]


def test_queued_additions_reserve_slots_and_keep_both_failures_and_limit_notice(
        dialog, qapp, files, tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{}", encoding="utf-8")
    dialog.add_files([str(broken), str(files[0])])
    dialog.add_files([str(files[1])] * MAX_SCANS)
    assert not dialog.add.isEnabled() and dialog.depth.isEnabled()
    dialog.add_files([str(files[0])])
    dialog.depth.setValue(3)
    _wait(qapp, lambda: dialog._current is None)
    assert len(dialog._scans) == MAX_SCANS - 1
    assert "broken.json" in dialog.status.text()
    assert i18n.tr("overview_scans_limit", limit=str(MAX_SCANS)) in dialog.status.text()
    assert dialog.add.isEnabled()
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    assert len(dialog._scans) == MAX_SCANS and not dialog.add.isEnabled()
    assert "broken.json" not in dialog.status.text()


def test_depth_changes_during_comparison_only_show_the_latest_result(dialog, qapp, files, monkeypatch):
    started, release = threading.Event(), threading.Event()
    depths = []

    def hold(scans, *, depth, cancel):
        depths.append(depth)
        if not started.is_set():
            started.set()
            release.wait(10)
        return overview(scans, depth=depth, cancel=cancel)

    monkeypatch.setattr(scan_overview, "overview", hold)
    initial = dialog.depth.value()
    dialog.add_files([str(files[0])])
    try:
        _wait(qapp, started.is_set)
        for depth in (1, 4, 3):
            dialog.depth.setValue(depth)
        assert not dialog.csv.isEnabled() and not dialog.list.count()
    finally:
        release.set()
    _wait(qapp, lambda: dialog._current is None)
    assert depths == [initial, 3] and dialog._overview.depth == 3


def test_stop_discards_all_unshown_imports_and_accepts_a_new_batch(dialog, qapp, files, tmp_path, monkeypatch):
    dialog.show()
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    assert not dialog.stop.isEnabled()
    first = dialog._scans[0]
    files[0].rename(tmp_path / "offline.json")
    busy = str(_save(tmp_path / "busy.json", {"Work": 12}))
    started, release = threading.Event(), threading.Event()
    reads = []

    def hold(file, **kwargs):
        reads.append(file)
        if file == busy:
            started.set()
            release.wait(10)
        return import_scan(file, **kwargs)

    monkeypatch.setattr(scan_overview, "import_scan", hold)
    missing = str(tmp_path / "missing.json")
    dialog.add_files([str(files[1]), missing])
    dialog.add_files([busy])
    try:
        _wait(qapp, started.is_set)
        dialog.add_files([busy] * MAX_SCANS)
        dialog.depth.setValue(4)
        worker = dialog._current
        dialog.stop.click()
        assert dialog.isVisible() and worker.cancel.is_set() and worker.superseded.is_set()
        assert dialog.status.text() == i18n.tr("saved_stopping")
        assert not any(control.isEnabled() for control in (dialog.stop, dialog.add, dialog.depth, dialog.csv))
        dialog.add_files([busy])
        assert _send_scan_drop(qapp, dialog, [QUrl.fromLocalFile(busy)]) == [None] * 3
        assert not dialog._pending
    finally:
        release.set()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.status.text() == i18n.tr("saved_stopped")
    assert dialog.list.count() == 1 and dialog._scans[0] is first and dialog.csv.isEnabled()
    dialog.add_files([str(files[1])])
    _wait(qapp, lambda: dialog._current is None)
    assert [item.label for item in dialog._scans] == ["Desk", "Laptop"]
    assert reads == [str(files[1]), missing, busy, str(files[1])]
    assert dialog.status.text() == i18n.tr("overview_scans_summary", shown="5", count="5")


@pytest.mark.parametrize("action", ["rename", "remove", "depth"])
def test_stop_ignores_late_results_and_keeps_the_displayed_comparison(dialog, qapp, files, monkeypatch, action):
    dialog.add_files(list(map(str, files)))
    _wait(qapp, lambda: dialog._current is None)
    dialog.list.setCurrentRow(1)
    dialog.table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    dialog.table.selectRow(2)
    result, model = dialog._overview, dialog.table.model()
    depth = dialog.depth.value()
    ready, release = threading.Event(), threading.Event()

    def hold(*args, **kwargs):
        computed = overview(*args, **kwargs)
        ready.set()
        release.wait(10)
        return computed

    monkeypatch.setattr(scan_overview, "overview", hold)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Changed", True))
    try:
        if action == "depth":
            dialog.depth.setValue(depth + 1)
        else:
            getattr(dialog, action).click()
        _wait(qapp, ready.is_set)
        dialog.stop.click()
        assert dialog._current.superseded.is_set()
    finally:
        release.set()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog.status.text() == i18n.tr("saved_stopped")
    assert dialog.table.model() is model and dialog._overview is result
    assert dialog.list.currentRow() == 1 and dialog.depth.value() == depth
    assert len(dialog._scans) == 2 and dialog._scans[1] is result.scans[1]
    assert dialog.table.horizontalHeader().sortIndicatorSection() == 2
    assert [index.row() for index in dialog.table.selectionModel().selectedRows()] == [2]
    assert dialog.changes.isEnabled() and dialog.rename.isEnabled() and dialog.remove.isEnabled()


def test_closing_the_overview_stops_indexing_the_current_file(dialog, qapp, files, monkeypatch):
    started, release = threading.Event(), threading.Event()
    visited = []

    def pause():
        visited.append(True)
        started.set()
        release.wait(10)

    monkeypatch.setattr(compare, "give_way", pause)
    dialog.add_files([str(files[0])])
    try:
        _wait(qapp, started.is_set)
        dialog.add_files([str(files[1])])
        dialog.depth.setValue(3)
        dialog.shutdown(wait=False)
    finally:
        release.set()
    _wait(qapp, lambda: not dialog._running)
    assert len(visited) == 1 and not dialog._scans


def test_at_most_sixteen_scans(dialog, qapp, files):
    dialog.add_files([str(files[0])] * (MAX_SCANS + 3))
    _wait(qapp, lambda: dialog._current is None)
    assert len(dialog._scans) == MAX_SCANS and not dialog.add.isEnabled()
    assert i18n.tr("overview_scans_limit", limit=str(MAX_SCANS)) in dialog.status.text()


def test_quick_additions_past_the_limit_end(dialog, qapp, files):
    dialog.add_files([str(files[0])] * MAX_SCANS)
    dialog.add_files([str(files[1])] * 4)  # before the first ones are read
    _wait(qapp, lambda: dialog._current is None)
    assert len(dialog._scans) == MAX_SCANS
    assert i18n.tr("overview_scans_limit", limit=str(MAX_SCANS)) in dialog.status.text()


def test_reports_hold_exact_bytes_and_escape_names(dialog, qapp, tmp_path, monkeypatch):
    hostile = _save(tmp_path / "=cmd<script>.json".replace("<script>", "x"), {"=SUM(A1)": 5, "<b>bold</b>": 7})
    dialog.add_files([str(hostile)])
    _wait(qapp, lambda: dialog._current is None)
    for kind in ("csv", "html"):
        target = tmp_path / f"out.{kind}"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args, path=target: (str(path), ""))
        dialog._export(kind)
        _wait(qapp, lambda: dialog._current is None)
        assert target.exists() and str(target) in dialog.status.text()
        assert dialog.add.isEnabled() and dialog.depth.isEnabled() and dialog.list.isEnabled()
    with (tmp_path / "out.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[0][1] == "'=cmdx" and ["'=SUM(A1)", "5", "0"] in rows
    html = (tmp_path / "out.html").read_text(encoding="utf-8")
    assert "<b>bold</b>" not in html and "&lt;b&gt;bold&lt;/b&gt;" in html
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: ("", ""))
    dialog._export("csv")


@pytest.mark.parametrize("kind", ["csv", "html"])
@pytest.mark.parametrize("published", [False, True])
def test_stop_export_reports_whether_replacement_happened(dialog, qapp, files, monkeypatch, kind, published):
    dialog.add_files(list(map(str, files)))
    _wait(qapp, lambda: dialog._current is None)
    target = files[0].with_suffix(f".{kind}")
    target.write_bytes(b"keep")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    warnings = []
    monkeypatch.setattr(scan_overview.QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    publication = export._publish
    started, release = threading.Event(), threading.Event()

    def hold(*args):
        if published:
            publication(*args)
        started.set()
        release.wait(10)
        if not published:
            publication(*args)

    monkeypatch.setattr(export, "_publish", hold)
    getattr(dialog, kind).click()
    try:
        _wait(qapp, started.is_set)
        dialog.stop.click()
        assert dialog._current.cancel.is_set() and not dialog.stop.isEnabled()
    finally:
        release.set()
    _wait(qapp, lambda: dialog._current is None)
    assert not warnings and not list(target.parent.glob(".file-tree-*.tmp"))
    assert dialog.csv.isEnabled() and dialog.html.isEnabled() and not dialog.stop.isEnabled()
    if published:
        assert target.read_bytes() != b"keep" and str(target) in dialog.status.text()
    else:
        assert target.read_bytes() == b"keep" and dialog.status.text() == i18n.tr("saved_stopped")


def test_export_discards_a_selection_if_the_overview_changed(dialog, qapp, files, tmp_path, monkeypatch):
    target = tmp_path / "keep.csv"
    target.write_bytes(b"keep")
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)

    def choose(*_):
        dialog.add_files([str(files[1])])
        _wait(qapp, lambda: dialog._current is None)
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    dialog.csv.click()
    _wait(qapp, lambda: dialog._current is None)
    assert len(dialog._scans) == 2 and target.read_bytes() == b"keep"


@pytest.mark.parametrize("kind", ["csv", "html"])
def test_a_failed_export_says_so(dialog, qapp, files, tmp_path, monkeypatch, kind):
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    told = []
    monkeypatch.setattr("je_file_tree.gui.scan_overview.QMessageBox.warning", lambda *args: told.append(args[2]))
    target = tmp_path / "missing" / f"x.{kind}"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    dialog._export(kind)
    _wait(qapp, lambda: dialog._current is None)
    assert len(told) == 1 and dialog.csv.isEnabled() and dialog.html.isEnabled()

    def interrupted(*args, **kwargs):
        raise InterruptedError("disk error")

    monkeypatch.setattr("je_file_tree.core.export.check_report_target", interrupted)
    dialog._export(kind)
    _wait(qapp, lambda: dialog._current is None)
    assert told[1:] == [i18n.tr("export_failed", reason="disk error")]


@pytest.mark.parametrize(("kind", "failure", "reason"), [
    ("csv", csv.Error, "bad field"),
    ("csv", ValueError, "bad amount"),
    ("html", ValueError, "bad value"),
    ("html", RuntimeError, "format failed"),
    ("csv", MemoryError, ""),
    ("html", ReportCancelledError, ""),
    ("csv", InterruptedError, ""),
])
def test_unsaved_overview_reports_the_failure_and_allows_retry(
        dialog, qapp, files, monkeypatch, kind, failure, reason):
    target = files[0].with_suffix(f".{kind}")
    target.write_bytes(b"previous report")
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    warnings = []
    monkeypatch.setattr("je_file_tree.gui.scan_overview.QMessageBox.warning", lambda *args: warnings.append(args[2]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))

    def fail(*args, cancel):
        if failure is InterruptedError:
            cancel.set()
        raise failure(reason)

    with monkeypatch.context() as patch:
        writer = "export_table_csv" if kind == "csv" else "write_html"
        patch.setattr(f"je_file_tree.gui.scan_overview.{writer}", fail)
        getattr(dialog, kind).click()
        _wait(qapp, lambda: dialog._current is None)
    assert target.read_bytes() == b"previous report"
    if failure in (ReportCancelledError, InterruptedError):
        assert dialog.status.text() == i18n.tr("saved_stopped") and not warnings
    else:
        assert warnings == [i18n.tr("export_failed", reason=reason or failure.__name__)]
        assert dialog.status.text() == warnings[0]
    getattr(dialog, kind).click()
    _wait(qapp, lambda: dialog._current is None)
    assert target.read_bytes() != b"previous report" and str(target) in dialog.status.text()


@pytest.mark.parametrize("kind", ["csv", "html"])
def test_report_never_replaces_a_loaded_scan_even_after_renaming(dialog, qapp, files, monkeypatch, kind):
    dialog.add_files([str(file) for file in files])
    _wait(qapp, lambda: dialog._current is None)
    dialog.list.setCurrentRow(1)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("Another name", True))
    dialog.rename.click()
    _wait(qapp, lambda: dialog._current is None)
    assert dialog._scans[1].label == "Another name"
    warnings = []
    monkeypatch.setattr("je_file_tree.gui.scan_overview.QMessageBox.warning", lambda *args: warnings.append(args[2]))
    for file in files:
        original = file.read_bytes()
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args, target=file: (str(target), ""))
        getattr(dialog, kind).click()
        _wait(qapp, lambda: dialog._current is None)
        assert file.read_bytes() == original
    assert warnings == [i18n.tr("overview_scans_output")] * 2


@pytest.mark.parametrize("kind", ["csv", "html"])
def test_report_recognises_a_detached_input_by_identity_and_path(dialog, qapp, files, tmp_path, monkeypatch, kind):
    source = files[0]
    alias = tmp_path / f"linked.{kind}"
    try:
        alias.hardlink_to(source)
    except OSError as error:
        pytest.skip(f"Hard links unavailable: {error}")
    dialog.add_files([str(source)])
    _wait(qapp, lambda: dialog._current is None)
    original = source.read_bytes()
    moved = source.rename(tmp_path / "detached.json")
    warnings = []
    monkeypatch.setattr("je_file_tree.gui.scan_overview.QMessageBox.warning", lambda *args: warnings.append(args[2]))
    report = tmp_path / f"report.{kind}"
    for target in (alias, source, report):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args, path=target: (str(path), ""))
        getattr(dialog, kind).click()
        _wait(qapp, lambda: dialog._current is None)
    assert alias.read_bytes() == original and os.path.samefile(alias, moved)
    assert not source.exists()
    assert report.stat().st_size > 0
    assert warnings == [i18n.tr("overview_scans_output")] * 2


def test_imported_scans_never_become_nodes(files):
    result = overview([import_scan(file) for file in files])
    seen, stack = set(), [result]
    while stack:
        value = stack.pop()
        assert not isinstance(value, Node)
        if id(value) in seen:
            continue
        seen.add(id(value))
        if isinstance(value, (tuple, list)):
            stack.extend(value)
        elif isinstance(value, dict):
            stack.extend(value.values())
        elif hasattr(value, "__slots__"):
            stack.extend(getattr(value, name) for name in value.__slots__)


def test_closing_joins_a_running_read(qapp, files):
    made = ScanOverviewDialog("B")
    made.add_files([str(file) for file in files])
    made.reject()
    _wait(qapp, lambda: not made._running or not any(worker.isRunning() for worker in made._running))
    made.deleteLater()


def test_the_window_opens_it_without_a_scan(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window_dialogs.ScanOverviewDialog, "exec", lambda made: opened.append(made) or 0)
    window._actions["scan_overview"].trigger()
    assert len(opened) == 1


def test_the_time_of_each_scan_reads_like_the_other_dates(qapp, files, tmp_path):
    plain = _save(tmp_path / "Old.json", {"Users": 10}, saved="")
    dialog = ScanOverviewDialog("auto")
    dialog.add_files([str(files[0]), str(plain)])
    _wait(qapp, lambda: dialog.list.count() == 2)
    shown = [dialog.list.item(row).text() for row in range(2)]
    assert "2026-11-01 10:00" in shown[0] and "T10:00" not in shown[0]
    assert i18n.tr("changes_unknown_time") in shown[1], "a scan without a time says so"
    dialog.close()
