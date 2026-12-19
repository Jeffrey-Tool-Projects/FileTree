"""The Programs tab is read-only, reads when shown, measures unscanned folders and never runs uninstallers."""

import os
import sys
import threading
from types import SimpleNamespace

from PySide6.QtCore import Qt

from conftest import make_tree
from test_gui import _wait, window as window  # noqa: PLC0414
from je_file_tree.core import programs as core
from je_file_tree.core.programs import FolderMeasure, Program, Programs
from je_file_tree.core.scanner import scan
from je_file_tree.gui import programs
from je_file_tree.gui.programs import ProgramsPanel
from je_file_tree.gui.results_view import PROGRAMS_TAB
from je_file_tree.gui.scan_worker import analyse


def _shown(panel: ProgramsPanel, root, qapp) -> None:
    panel.set_root(root)
    panel.set_active(True)
    _wait(qapp, lambda: not panel.busy)


def test_sizes_come_from_the_scan_a_measured_folder_or_the_installer(qapp, tmp_path, monkeypatch):
    make_tree(tmp_path, {"scanned": {"Game": {"game.pak": b"g" * 300}},
                         "elsewhere": {"Editor": {"bin": {"editor.exe": b"e" * 120}, "notes.txt": b"n" * 5}}})
    root = scan(tmp_path / "scanned").root
    game = root.children[0]
    rows = [Program("中文 Game", "v1", "", "steam", game.path, 99999, game, True),
            Program("Editor", "2.0", "Maker", "registry", str(tmp_path / "elsewhere" / "Editor"), None),
            Program("Estimated", "", "", "registry", "", 4096),
            Program("Nothing known", "", "", "registry", "", None)]
    monkeypatch.setattr(programs, "installed_programs", lambda *_args, **_kwargs: Programs(rows, 4, 0))
    panel = ProgramsPanel()
    _shown(panel, root, qapp)
    model = panel.model
    by_name = {row.name: row for row in model.rows()}
    assert model.size_of(by_name["中文 Game"]) == 300
    assert model.basis(by_name["中文 Game"]) == "scanned"
    assert model.size_of(by_name["Editor"]) == 125
    assert model.basis(by_name["Editor"]) == "measured"
    assert model.size_of(by_name["Estimated"]) == 4096
    assert model.basis(by_name["Estimated"]) == "reported"
    assert model.size_of(by_name["Nothing known"]) is None
    assert model.basis(by_name["Nothing known"]) == "unknown"
    names = [panel.proxy.index(row, 0).data() for row in range(panel.proxy.rowCount())]
    assert names == ["Estimated", "中文 Game", "Editor", "Nothing known"], "largest first, unknown last"
    top = panel.proxy.index(1, 0)
    assert not model.flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsEditable
    selected = []
    panel.selected.connect(selected.append)
    panel._activate(top)
    assert selected == [game]
    requested = []
    panel.history_requested.connect(requested.append)
    panel.view.setCurrentIndex(top)
    panel.history_button.click()
    assert requested == [game]
    panel.view.setCurrentIndex(panel.proxy.index(0, 0))
    assert not panel.history_button.isEnabled()
    panel.stop(wait=True)
    panel.deleteLater()


def test_nothing_is_read_until_the_tab_is_shown_and_the_os_page_is_fixed(qapp, sample_tree, monkeypatch):
    calls = []
    monkeypatch.setattr(programs, "installed_programs",
                        lambda *_args, **_kwargs: calls.append(1) or Programs([], 0, 0))
    panel = ProgramsPanel()
    panel.set_root(scan(sample_tree).root)
    assert calls == []
    assert not panel.busy
    panel.set_active(True)
    _wait(qapp, lambda: not panel.busy)
    assert calls == [1]
    panel.set_active(False)
    panel.refresh()  # the results changed while hidden: read again on the next showing only
    assert calls == [1]
    opened = []
    monkeypatch.setattr(programs, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(programs.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) and True)
    panel.open_uninstall_page()
    assert opened == ["ms-settings:appsfeatures"]
    panel.deleteLater()


def test_drive_roots_are_never_measured_and_each_folder_only_once(qapp, sample_tree, monkeypatch):
    folder = str(sample_tree / "photos")
    rows = [Program("A", "", "", "registry", folder, None), Program("B", "", "", "registry", folder + os.sep, None),
            Program("Root", "", "", "registry", "C:\\" if sys.platform == "win32" else "/", None),
            Program("Top", "", "", "registry", "C:\\Program Files" if sys.platform == "win32" else "/opt", None)]
    monkeypatch.setattr(programs, "installed_programs", lambda *_args, **_kwargs: Programs(rows, 4, 0))
    measured = []
    monkeypatch.setattr(programs, "measure_folder",
                        lambda path, **_kwargs: measured.append(path) or FolderMeasure(250, 2, True))
    panel = ProgramsPanel()
    _shown(panel, scan(sample_tree / "code").root, qapp)
    assert measured == [folder]
    assert [panel.model.size_of(row) for row in panel.model.rows()].count(250) == 2
    panel.deleteLater()


def test_stop_cancels_a_measurement_and_late_results_are_ignored(qapp, sample_tree, monkeypatch):
    entered = threading.Event()

    def waiting(_path, *, cancel, **_kwargs):
        entered.set()
        assert cancel.wait(10)

    rows = [Program("Slow", "", "", "registry", str(sample_tree / "photos"), None)]
    monkeypatch.setattr(programs, "installed_programs", lambda *_args, **_kwargs: Programs(rows, 1, 0))
    monkeypatch.setattr(programs, "measure_folder", waiting)
    panel = ProgramsPanel()
    panel.set_root(scan(sample_tree / "code").root)
    panel.set_active(True)
    _wait(qapp, entered.is_set)
    assert panel.model.basis(rows[0]) == "measuring"
    assert panel.stop_button.isEnabled()
    panel.stop(wait=True)
    assert not panel.busy
    assert panel.model.basis(rows[0]) == "unknown"
    panel.deleteLater()


def test_the_menu_action_opens_the_tab_which_follows_the_scan(window, qapp, sample_tree, monkeypatch):
    seen = []
    monkeypatch.setattr(programs, "installed_programs",
                        lambda root, **_kwargs: seen.append(root) or Programs([], 0, 0))
    assert window._actions["programs"].isVisible() == (sys.platform == "win32")
    assert not window._actions["programs"].isEnabled()
    window.results.show_outcome(analyse(scan(sample_tree)))
    window._update_actions()
    assert window._actions["programs"].isEnabled() == (sys.platform == "win32")
    window.show_programs()
    assert window.results.tabs.currentIndex() == PROGRAMS_TAB
    _wait(qapp, lambda: not window.results.programs.busy)
    assert seen == [window.results.outcome.result.root]
    assert core.installed_programs(window.results.outcome.result.root) is not None


def test_programs_tab_shows_drive_column_and_filters_by_drive(qapp, sample_tree, monkeypatch):
    rows = [
        Program("Alpha", "", "", "registry", r"C:\Program Files\Alpha", 5000),
        Program("Beta", "", "", "steam", r"D:\Games\Beta", 9000),
        Program("Gamma", "", "", "registry", r"D:\Apps\Gamma", 2000),
        Program("UnknownLoc", "", "", "registry", "", 1000),
    ]
    monkeypatch.setattr(programs, "installed_programs", lambda *_args, **_kwargs: Programs(rows, 4, 0))
    monkeypatch.setattr(programs, "measure_folder", lambda *_args, **_kwargs: FolderMeasure(0, 0, False))
    panel = ProgramsPanel()
    _shown(panel, scan(sample_tree).root, qapp)
    by_name = {panel.proxy.index(row, 0).data(): panel.proxy.index(row, programs.DRIVE_COLUMN).data()
               for row in range(panel.proxy.rowCount())}
    assert by_name["Alpha"] == "C:"
    assert by_name["Beta"] == "D:"
    assert by_name["Gamma"] == "D:"
    drives = [panel.drive_filter.itemData(i) for i in range(panel.drive_filter.count())]
    assert drives == ["", "C:", "D:", programs._UNKNOWN_DRIVE]
    panel.drive_filter.setCurrentIndex(drives.index("D:"))
    assert [panel.proxy.index(row, 0).data() for row in range(panel.proxy.rowCount())] == ["Beta", "Gamma"]
    panel.drive_filter.setCurrentIndex(drives.index("C:"))
    assert [panel.proxy.index(row, 0).data() for row in range(panel.proxy.rowCount())] == ["Alpha"]
    panel.drive_filter.setCurrentIndex(drives.index(programs._UNKNOWN_DRIVE))
    assert [panel.proxy.index(row, 0).data() for row in range(panel.proxy.rowCount())] == ["UnknownLoc"]
    panel.drive_filter.setCurrentIndex(0)
    assert panel.proxy.rowCount() == 4
    panel.stop(wait=True)
    panel.deleteLater()


def _leftover_result(root):
    from je_file_tree.core.leftovers import Leftover, Leftovers
    folders = [child for child in root.children if child.is_dir]
    rows = [Leftover(folders[0], "roaming", 1_700_000_000.0, False, True),
            Leftover(folders[1], "program_files", 0.0, True, False)]
    return Programs([], 0, 0, Leftovers(rows, 2, True))


def test_leftovers_page_lists_folders_shows_them_and_hands_removal_to_the_window(qapp, tmp_path, monkeypatch):
    make_tree(tmp_path, {"OldGame": {"save.dat": b"s" * 50}, "Gone": {"app.exe": b"e" * 10}})
    root = scan(tmp_path).root
    monkeypatch.setattr(programs, "installed_programs",
                        lambda *_args, **kwargs: kwargs["leftovers"] and _leftover_result(root))
    panel = ProgramsPanel()
    _shown(panel, root, qapp)
    page = panel.leftovers
    assert page.model.rowCount() == 2 and "2" in page.status.text()
    cells = [page.model.index(row, column).data() for row in range(2) for column in (0, 2, 4)]
    assert "AppData\\Roaming" in cells and "Program Files" in cells
    assert any("Saved games" in str(cell) for cell in cells) and any("Program files" in str(cell) for cell in cells)
    panel.show_leftovers()
    assert panel.pages.currentWidget() is page and not panel.drive_filter.isVisibleTo(panel)
    assert not page.trash_button.isEnabled()
    page.view.selectAll()
    requested, selected = [], []
    panel.review_requested.connect(requested.append)
    panel.selected.connect(selected.append)
    page.trash_button.click()
    assert sorted(node.name for node in requested[0]) == ["Gone", "OldGame"]
    page._activate(page.proxy.index(0, 0))
    assert selected and selected[0] in requested[0]
    panel.filter.setText("gone")
    assert page.proxy.rowCount() == 1
    panel.stop(wait=True)
    panel.deleteLater()


def test_leftovers_page_explains_when_it_cannot_look(qapp, sample_tree, monkeypatch):
    from je_file_tree.core.leftovers import Leftovers
    from je_file_tree.gui.i18n import tr
    root = scan(sample_tree).root
    result = Programs([], 0, 0, Leftovers([], 0, False))
    monkeypatch.setattr(programs, "installed_programs", lambda *_args, **_kwargs: result)
    panel = ProgramsPanel()
    _shown(panel, root, qapp)
    assert panel.leftovers.status.text() == tr("leftover_unavailable")
    panel.leftovers.show_result(Leftovers([], 0, True), root)
    assert panel.leftovers.status.text() == tr("leftover_none")
    panel.deleteLater()


def test_the_leftovers_menu_action_opens_the_page(window, qapp, sample_tree, monkeypatch):
    monkeypatch.setattr(programs, "installed_programs", lambda *_args, **_kwargs: Programs([], 0, 0))
    window.results.show_outcome(analyse(scan(sample_tree)))
    window._update_actions()
    assert window._actions["leftovers"].isEnabled() == (sys.platform == "win32")
    window.show_leftovers()
    assert window.results.tabs.currentIndex() == PROGRAMS_TAB
    assert window.results.programs.pages.currentWidget() is window.results.programs.leftovers
    _wait(qapp, lambda: not window.results.programs.busy)


def test_an_opened_file_list_is_never_checked_for_leftovers(window, qapp, tmp_path, monkeypatch):
    from je_file_tree.core.csv_import import import_csv
    from je_file_tree.gui.i18n import tr
    listing = tmp_path / "other.csv"
    listing.write_text('path,size_bytes\n"C:\\\\Program Files\\\\Gone\\\\app.exe",10\n', encoding="utf-8")
    asked = []

    def installed(root, *, partial=False, cancel=None, leftovers=False):
        asked.append(leftovers)
        return Programs([], 0, 0, None)

    monkeypatch.setattr(programs, "installed_programs", installed)
    window.results.show_outcome(analyse(import_csv(listing)))
    window.results.tabs.setCurrentIndex(PROGRAMS_TAB)
    _wait(qapp, lambda: asked and not window.results.programs.busy)
    assert asked == [False]
    page = window.results.programs.leftovers
    assert page.status.text() == tr("leftover_imported")


def test_several_leftovers_get_the_review_table_and_one_goes_straight_to_the_question(window, qapp, tmp_path,
                                                                                   monkeypatch):
    from PySide6.QtWidgets import QDialog, QMessageBox
    from je_file_tree.gui import main_window
    from je_file_tree.gui.cleanup_review import CleanupReview
    for name in ("Gone", "Old"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "data.bin").write_bytes(b"x")
    window.results.show_outcome(analyse(scan(tmp_path)))
    nodes = [node for node in window.results.tree_model.root.children if node.name in ("Gone", "Old")]
    reviewed, asked = [], []
    monkeypatch.setattr(CleanupReview, "exec", lambda dialog: reviewed.append(len(dialog.selected_nodes()))
                        or QDialog.DialogCode.Rejected)
    monkeypatch.setattr(main_window, "confirm_entry_move", lambda *_args, **_kwargs: asked.append(True)
                        or QMessageBox.StandardButton.No)
    window.results.programs.review_requested.emit(nodes)
    assert reviewed == [2] and asked == []  # the review was declined: no question follows
    window.results.programs.review_requested.emit(nodes[:1])
    assert reviewed == [2] and asked == [True]


def test_leftovers_can_be_added_to_the_review_queue(window, qapp, tmp_path):
    from je_file_tree.core.review_queue import Source
    (tmp_path / "Gone").mkdir()
    (tmp_path / "Gone" / "data.bin").write_bytes(b"x")
    window.results.show_outcome(analyse(scan(tmp_path)))
    gone = next(node for node in window.results.tree_model.root.children if node.name == "Gone")
    window.results.programs.leftovers.queue_requested.emit([gone])
    assert window.review_queue.queue.plan().sources[gone] == {Source.LEFTOVERS}
