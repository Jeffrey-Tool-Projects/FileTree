"""More WizTree conveniences: accent-insensitive names, split names, drag out, Ctrl+wheel, keys, taskbar."""

from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from test_gui import window as window  # noqa: PLC0414
from je_file_tree import cli
from je_file_tree.core.export import split_path
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.search import search
from je_file_tree.core.search_terms import fold_accents, name_matcher
from je_file_tree.gui import taskbar_progress
from je_file_tree.gui.drag_out import DragOut, dragged_nodes, mime_for
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.window_settings import RESULTS_PAGE
from je_file_tree.gui.taskbar_progress import INDETERMINATE, NORMAL, NO_PROGRESS, PAUSED, TaskbarProgress, drive_used
from je_file_tree.gui.text_size import text_percent


def test_names_match_without_latin_accents_but_keep_other_marks():
    assert fold_accents("Mêlée Ångström") == "Melee Angstrom"
    assert fold_accents("資料夾") == "資料夾" and fold_accents("が") == "が"
    assert name_matcher("melee")("Mêlée.txt") and name_matcher("*.cafe")("menu.CAFÉ")
    assert not name_matcher("か")("が")
    root = Node("root", True, children=[Node("Pokémon.sav", False), Node("other", False)])
    assert [node.name for node in search(root, "pokemon").matches] == ["Pokémon.sav"]


def test_split_names_in_console_exports(tmp_path: Path, capsys):
    data = tmp_path / "data"
    (data / "sub").mkdir(parents=True)
    (data / "sub" / "clip.MP4").write_bytes(b"x" * 10)
    node = next(scan(data).root.iter_files())
    anchor, folder, name, extension = split_path(node)
    assert (folder, name, extension) == (str(data / "sub"), "clip.MP4", ".mp4") and anchor
    target = tmp_path / "largest.csv"
    assert cli.main(["scan", str(data), "--largest", str(target), "--split-names"]) == cli.OK
    capsys.readouterr()
    with target.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert (row["name"], row["extension"], row["folder"]) == ("clip.MP4", ".mp4", str(data / "sub"))


def test_dragging_out_offers_scanned_entries_as_copies(window, qapp, sample_tree, monkeypatch):
    window.results.show_outcome(analyse(scan(sample_tree)))
    table = window.results.largest_table
    table.selectAll()
    nodes = dragged_nodes(table)
    assert nodes and all(node.snapshot is not None for node in nodes)
    urls = [url.toLocalFile() for url in mime_for(nodes).urls()]
    assert sorted(Path(url) for url in urls) == sorted(Path(node.path) for node in nodes)
    assert dragged_nodes(table) == nodes
    started = []
    filter_ = next(child for child in table.viewport().children() if isinstance(child, DragOut))
    monkeypatch.setattr(filter_, "start", lambda: started.append(1) or True)
    viewport = table.viewport()
    point = table.visualRect(table.model().index(0, 0)).center()
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(point), QPointF(point), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    far = QPointF(point + QPoint(QApplication.startDragDistance() + 5, 0))
    move = QMouseEvent(QEvent.Type.MouseMove, far, far, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    assert not filter_.eventFilter(viewport, press)
    assert filter_.eventFilter(viewport, move) and started == [1]
    unscanned = Node("virtual", False)
    assert unscanned not in dragged_nodes(table)


def test_ctrl_wheel_over_a_list_changes_the_text_size(window, qapp, sample_tree):
    window.results.show_outcome(analyse(scan(sample_tree)))
    viewport = window.results.largest_table.viewport()
    before = text_percent()
    try:
        wheel = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(viewport, wheel)
        assert text_percent() > before
        plain = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        larger = text_percent()
        QApplication.sendEvent(viewport, plain)
        assert text_percent() == larger
    finally:
        window.text_size_menu.choose(before)


def test_rescan_selected_and_rename_keys(window, qapp, sample_tree, monkeypatch):
    window.results.show_outcome(analyse(scan(sample_tree)))
    window._update_actions()
    assert window._actions["rescan_selected"].shortcut().toString() == "Ctrl+F5"
    assert window._actions["rename"].shortcut().toString() == "F2"
    root = window.results.outcome.result.root
    photo = next(node for node in root.iter_nodes() if node.name == "a.jpg")
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.results.select_node(photo)
    rescanned, renamed = [], []
    monkeypatch.setattr(window, "rescan_folder", rescanned.append)
    monkeypatch.setattr(window, "show_namespace", lambda picked, **kwargs: renamed.append((picked, kwargs)))
    window.rescan_selected()
    assert rescanned == [photo.parent]
    window.rename_selected()
    assert renamed and renamed[0][1] == {"rename": True}


def test_taskbar_progress_states(monkeypatch, qapp):
    from PySide6.QtWidgets import QWidget
    calls = []
    bar = TaskbarProgress(QWidget())
    monkeypatch.setattr(bar, "_call", lambda slot, _types, *values: calls.append((slot, values)))
    bar.moving()
    bar.moving()  # the same state is sent once
    bar.show(25, 100)
    bar.paused()
    bar.clear()
    states = [values[0] for slot, values in calls if slot == taskbar_progress._SET_PROGRESS_STATE]
    assert states == [INDETERMINATE, NORMAL, PAUSED, NO_PROGRESS]
    assert (taskbar_progress._SET_PROGRESS_VALUE, (2500, 10000)) in calls
    assert drive_used(str(Path.cwd() / "not-a-drive-root")) is None


def test_every_window_shares_one_application_wheel_filter(qapp, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMenu, QWidget
    from je_file_tree.gui import text_size

    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    owners = [QWidget() for _ in range(5)]
    menus = [text_size.TextSizeMenu(QMenu(owner), settings, owner) for owner in owners]
    sizer = text_size._wheel_sizer()
    assert all(text_size._wheel_sizer() is sizer for _ in range(3))
    registered = {id(reference()) for reference in sizer.menus if reference() is not None}
    assert {id(menu) for menu in menus} <= registered
    for owner in owners:
        owner.deleteLater()
