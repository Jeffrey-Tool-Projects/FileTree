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



def test_split_names_never_start_a_cell_like_a_formula(tmp_path: Path, capsys):
    data = tmp_path / "data"
    (data / "+sub").mkdir(parents=True)
    (data / "+sub" / "=HYPERLINK(1).txt").write_bytes(b"x")
    target = tmp_path / "largest.csv"
    assert cli.main(["scan", str(data), "--largest", str(target), "--split-names"]) == cli.OK
    capsys.readouterr()
    with target.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["name"] == "'=HYPERLINK(1).txt" and row["folder"] == str(data / "+sub")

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
    from je_file_tree.gui.text_size import text_size_controller
    window.results.show_outcome(analyse(scan(sample_tree)))
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    qapp.processEvents()
    menu = window.text_size_menu
    table = window.results.largest_table
    assert menu.list_at(table.viewport()) is table and menu.list_at(window) is None
    handle = window.window().windowHandle()
    assert menu._watched is handle
    controller = text_size_controller()
    choice, before = controller.choice, text_percent()
    centre = table.viewport().rect().center()
    local = QPointF(table.viewport().mapTo(window.window(), centre))
    globe = QPointF(table.viewport().mapToGlobal(centre))
    try:
        wheel = QWheelEvent(local, globe, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False)
        if QApplication.widgetAt(globe.toPoint()) is not None:  # the offscreen platform may not place windows
            assert menu.eventFilter(handle, wheel)
        else:
            menu.wheel(120)
        assert text_percent() > before
        plain = QWheelEvent(local, globe, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        assert not menu.eventFilter(handle, plain)
    finally:
        controller.apply(choice, window.window())  # restore the shared choice itself, automatic included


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



def test_the_taskbar_turns_paused_only_when_the_scan_really_paused(window, monkeypatch):
    from types import SimpleNamespace
    seen = []
    monkeypatch.setattr(window.taskbar, "paused", lambda: seen.append("paused"))
    monkeypatch.setattr(window.taskbar, "moving", lambda: seen.append("moving"))
    monkeypatch.setattr(window.results.scan_bar, "analysing", lambda: seen.append("analysing"))
    window._worker = SimpleNamespace(set_paused=lambda _paused: False)  # already analysing: cannot pause
    try:
        window.pause_scan(True)
        assert seen == ["analysing", "moving"]
        seen.clear()
        window._worker = SimpleNamespace(set_paused=lambda _paused: True)
        window.pause_scan(True)
        window.pause_scan(False)
        assert seen == ["paused", "moving"]
    finally:
        window._worker = None


def test_a_slow_drive_size_never_holds_up_the_window(window, qapp, tmp_path, monkeypatch):
    import threading
    import time
    from je_file_tree.gui import window_scans
    asked, release = [], threading.Event()

    def slow(path):
        asked.append(threading.current_thread() is threading.main_thread())
        release.wait(5)
        return 1000

    monkeypatch.setattr(window_scans, "drive_used", slow)
    (tmp_path / "a.bin").write_bytes(b"a")
    started = time.monotonic()
    window.start_scan(str(tmp_path))
    assert time.monotonic() - started < 2
    release.set()
    from test_gui import _wait
    _wait(qapp, lambda: window.results.outcome is not None and bool(asked))
    assert asked == [False]

def test_ctrl_wheel_never_filters_the_whole_application(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QMenu, QWidget
    from je_file_tree.gui import text_size

    installed = []
    monkeypatch.setattr(QCoreApplication.instance(), "installEventFilter", installed.append, raising=False)
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    owner = QWidget()
    text_size.TextSizeMenu(QMenu(owner), settings, owner)
    assert installed == [], "an application-wide filter slows every event (U-20261218-18)"
    owner.deleteLater()
