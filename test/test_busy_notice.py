"""Actions that wait for a running scan or operation say so when used, instead of doing nothing."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton

from conftest import make_tree
from test_workspace_gui import workspace as workspace  # noqa: PLC0414
from je_file_tree.gui import i18n, notices
from je_file_tree.gui import main_window as main_window_module
from je_file_tree.gui.app import create_window
from je_file_tree.gui.busy_notice import action_name, busy_text
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CONTENTS_TAB, DASHBOARD_TAB, SEARCH_TAB


def _wait(app: QApplication, done, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < deadline, "timed out"
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    main = create_window(settings)
    yield main
    main._worker = None
    main._trash_worker = None
    main.close()
    _wait(qapp, lambda: main._close_ready)
    main.deleteLater()
    QCoreApplication.sendPostedEvents(main, QEvent.Type.DeferredDelete)
    i18n.set_language(i18n.DEFAULT_LANGUAGE)


@pytest.fixture
def scanned(window, qapp: QApplication, tmp_path: Path):
    folder = tmp_path / "scan"
    folder.mkdir()
    make_tree(folder, {"photos": {"a.jpg": b"a" * 300}, "notes.txt": b"n" * 20})
    window.start_scan(str(folder))
    _wait(qapp, lambda: window.results.outcome is not None and window._worker is None)
    return window.results.outcome.result.root


def test_action_names_read_like_part_of_a_sentence():
    assert action_name("&Move to Recycle Bin") == "Move to Recycle Bin"
    assert action_name("Export the chart…") == "Export the chart"
    assert action_name("Save && close...") == "Save & close"


def test_every_language_names_the_action_in_both_notices():
    for language in i18n.STRINGS:
        i18n.set_language(language)
        assert "Rescan" in busy_text("&Rescan…", scanning=True)
        assert "Rescan" in busy_text("Rescan", scanning=False)
    i18n.set_language("en")
    assert busy_text("Rescan", scanning=True) != busy_text("Rescan", scanning=False)


def test_menu_actions_stay_enabled_during_a_scan_and_explain_instead_of_running(window, scanned, monkeypatch):
    monkeypatch.setattr(window, "move_to_trash", lambda *_args, **_kwargs: pytest.fail("ran during a scan"))
    window._worker = object()  # a running scan
    window._update_actions()
    for key in ("trash", "permanent_delete", "rescan", "find", "export_json"):
        assert window._actions[key].isEnabled(), key
    window.results.select_node(scanned.children[0])
    for key in ("rename", "rescan_selected", "volumes", "disks", "open_csv"):
        action = window._actions[key]
        assert action.isEnabled(), key
        action.trigger()
        assert window.statusBar().currentMessage() == busy_text(action.text(), scanning=True)
    window._actions["trash"].trigger()
    assert window.statusBar().currentMessage() == busy_text(window._actions["trash"].text(), scanning=True)
    rescans = []
    monkeypatch.setattr(window, "start_scan", lambda *args, **_kwargs: rescans.append(args))
    window._actions["rescan"].trigger()
    assert rescans == []
    assert window.statusBar().currentMessage() == busy_text(window._actions["rescan"].text(), scanning=True)
    window._worker = None
    window._update_actions()
    window._actions["rescan"].trigger()  # once the scan is over the action simply runs
    assert len(rescans) == 1


def test_disabled_clicks_explain_the_scan_only_in_their_tab(workspace, sample_tree, monkeypatch):
    other, main = workspace.current, workspace.add_tab()
    warnings = []
    monkeypatch.setattr(notices, "warn_once", lambda owner, title, message: warnings.append((owner, message)))
    monkeypatch.setattr(main, "_dispatch_scan", lambda worker: None)
    workspace.show()
    main.start_scan(str(sample_tree))
    view = main.results
    view.tabs.setCurrentIndex(CONTENTS_TAB)
    QTest.mouseClick(view.contents.up, Qt.LeftButton)
    assert warnings.pop() == (main, f"{tr('contents_up')} · {tr('palette_unavailable')}")
    view.show_dashboard.trigger()
    summary = view.dashboard.summary
    for button in (summary.values[0], view.dashboard.cards.buttons["large"]):
        assert button.isVisible() and not button.isEnabled()
        QTest.mouseClick(button, Qt.LeftButton)
        assert warnings.pop() == (main, busy_text(button.accessibleName(), scanning=True))
        assert view.tabs.currentIndex() == DASHBOARD_TAB and not button.isEnabled()
    view.tabs.setCurrentIndex(SEARCH_TAB)
    field = view.search.box
    assert field.isVisible() and not field.isEnabled()
    QTest.mouseClick(field, Qt.LeftButton)
    assert warnings.pop() == (main, busy_text(tr("tab_search"), scanning=True))
    menu, find = main._menus["menu_file"], main._actions["find"]
    assert not find.isEnabled()
    menu.popup(main.mapToGlobal(main.rect().center()))
    QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(find).center())
    assert warnings.pop() == (main, busy_text(find.text(), scanning=True))
    menu.close()

    dialog = QDialog(main)
    unrelated = QPushButton("Other", dialog)
    unrelated.setEnabled(False)
    dialog.show()
    QTest.mouseClick(unrelated, Qt.LeftButton)
    dialog.close()
    workspace.tabs.setCurrentWidget(other)
    QTest.mouseClick(other.results.search.box, Qt.LeftButton)
    workspace.tabs.setCurrentWidget(main)
    QTest.mouseClick(view.scan_bar._pause, Qt.LeftButton)
    assert view.scan_bar._pause.isChecked()
    QTest.mouseClick(view.scan_bar._stop, Qt.LeftButton)
    assert main._worker is None
    QTest.mouseClick(field, Qt.LeftButton)
    assert not warnings


def test_a_live_tree_before_any_result_offers_its_actions_with_the_notice(window, scanned):
    window.results._outcome = None  # a first scan: only the live tree is on screen
    window._worker = object()
    window._update_actions()
    assert window._actions["trash"].isEnabled() and window._actions["export_json"].isEnabled()
    window._worker = None
    window._update_actions()
    assert not window._actions["trash"].isEnabled() and not window._actions["export_json"].isEnabled()


def test_removals_from_menus_and_panels_explain_while_a_scan_runs(window, scanned):
    entry = scanned.children[0]
    window._worker = object()
    window.move_to_trash([entry])  # a context menu or a clean-up panel button calls these directly
    assert window.statusBar().currentMessage() == busy_text(tr("action_trash"), scanning=True)
    window.delete_permanently([entry])
    assert window.statusBar().currentMessage() == busy_text(tr("permanent_delete"), scanning=True)
    assert entry in scanned.children


def test_rescan_this_folder_in_the_context_menu_explains_while_a_scan_runs(window, scanned, monkeypatch):
    folder = next(child for child in scanned.children if child.is_dir)

    class ChoosingMenu(QMenu):
        def exec(self, *_args: object) -> None:  # instead of waiting for a click, choose Rescan this folder
            next(action for action in self.actions() if action.text() == tr("menu_rescan_here")).trigger()

    monkeypatch.setattr(main_window_module, "QMenu", ChoosingMenu)
    monkeypatch.setattr(window, "rescan_folder", lambda *_args, **_kwargs: pytest.fail("ran during a scan"))
    window._worker = object()
    window.show_menu_for(folder, [folder], window.mapToGlobal(window.rect().center()))
    assert window.statusBar().currentMessage() == busy_text(tr("menu_rescan_here"), scanning=True)


def test_another_operation_makes_scan_starting_actions_wait_too(window, scanned, monkeypatch):
    monkeypatch.setattr(main_window_module.QFileDialog, "getExistingDirectory",
                        lambda *_args, **_kwargs: pytest.fail("asked for a folder during an operation"))
    window._trash_worker = object()  # a move to the Recycle Bin is running
    window._update_actions()
    assert window._actions["open"].isEnabled()
    window._actions["open"].trigger()
    assert window.statusBar().currentMessage() == busy_text(window._actions["open"].text(), scanning=False)
    window._trash_worker = None
    window._worker = object()  # a scan alone does not hold up Open: choosing a folder starts a new scan
    assert not window._explain_busy(window._actions["open"].text(), scan=False)
