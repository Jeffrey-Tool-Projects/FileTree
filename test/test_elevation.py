"""Asking for administrator rights: the restart command, the start-up prompt and the window's offers."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest
from test_gui import _wait
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

import je_file_tree
from je_file_tree.core import scanner
from je_file_tree.gui import app, elevation, i18n
from je_file_tree.gui.app import create_window, wants_admin_prompt
from je_file_tree.gui.startup_state import WorkspaceState, workspace_state
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.strings import STRINGS
from je_file_tree.gui.window_settings import ASK_ADMIN_KEY
from je_file_tree.gui.qt_translation import apply_qt_translation


def test_a_built_program_restarts_itself_with_the_same_arguments(tmp_path: Path) -> None:
    program, parameters, folder = elevation.relaunch_command(
        ["D:\\My Files"], is_compiled=True, executable="ignored", program_path=str(tmp_path / "FileTree.exe"))
    assert program == str(tmp_path / "FileTree.exe")
    assert parameters == '"D:\\My Files"'
    assert folder == os.getcwd()


def test_from_python_it_runs_the_package_with_the_windowless_interpreter(tmp_path: Path) -> None:
    (tmp_path / "python.exe").write_bytes(b"")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    program, parameters, folder = elevation.relaunch_command(
        ["C:\\data"], is_compiled=False, executable=str(tmp_path / "python.exe"), program_path="start_file_tree.py")
    assert program == str(tmp_path / "pythonw.exe")
    assert parameters == "-m je_file_tree C:\\data"
    assert Path(folder) == Path(je_file_tree.__file__).resolve().parents[1]


def test_without_a_windowless_interpreter_it_uses_the_one_it_has(tmp_path: Path) -> None:
    program, _, _ = elevation.relaunch_command(
        [], is_compiled=False, executable=str(tmp_path / "python3"), program_path="x")
    assert program == str(tmp_path / "python3")


def test_only_windows_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(elevation.sys, "platform", "linux")
    assert not elevation.supported()
    assert not elevation.is_elevated()
    assert not elevation.can_elevate()
    assert not elevation.relaunch_elevated(["x"]), "nothing to start where there is no prompt"


def test_the_check_answers_a_plain_yes_or_no() -> None:
    assert isinstance(elevation.is_elevated(), bool)
    assert elevation.can_elevate() == (elevation.supported() and not elevation.is_elevated())


def test_the_start_up_prompt_follows_the_setting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(elevation, "can_elevate", lambda: True)
    assert not wants_admin_prompt(settings), "off until asked for: a first start shows the window, not UAC"
    settings.setValue(ASK_ADMIN_KEY, True)
    assert wants_admin_prompt(settings)
    monkeypatch.setattr(elevation, "can_elevate", lambda: False)
    assert not wants_admin_prompt(settings), "already an administrator, or not Windows"


def test_main_stops_when_the_elevated_copy_started(monkeypatch: pytest.MonkeyPatch, qapp: QApplication) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(app, "wants_admin_prompt", lambda _settings: True)
    monkeypatch.setattr(elevation, "relaunch_elevated", lambda arguments: started.append(arguments) or True)
    monkeypatch.setattr(app, "create_window", lambda *_args: pytest.fail("no window when the new copy runs"))
    assert app.main(["C:\\data"]) == 0
    assert started == [["C:\\data"]]


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(elevation, "can_elevate", lambda: True)
    monkeypatch.setattr(elevation, "supported", lambda: True)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    main = create_window(settings)
    yield main
    MainWindow.close(main)  # use the real teardown even when a case replaces the instance's close action
    _wait(qapp, lambda: main._close_ready)
    main.deleteLater()
    i18n.set_language(i18n.DEFAULT_LANGUAGE)
    apply_qt_translation(i18n.DEFAULT_LANGUAGE)


def test_the_menu_offers_a_restart_and_the_start_up_setting(window: MainWindow) -> None:
    assert window.results._problems_bar.isHidden(), "no offer before a scan found denied folders"
    assert window._actions["elevate"].isVisible()
    assert window._actions["ask_admin"].isVisible()
    assert not window._actions["ask_admin"].isChecked()
    window._actions["ask_admin"].trigger()
    assert str(window.settings.value(ASK_ADMIN_KEY)).lower() == "true"


def test_the_help_names_the_menu_each_command_is_really_in(window: MainWindow) -> None:
    """The guide behind F1 sends people to a menu: the command must be there, in every language."""
    entries = {menu: {action.text() for action in shown.actions()} for menu, shown in window._menus.items()}
    for language, table in STRINGS.items():
        paths = re.findall(r"\{(menu_\w+)\}\s*→\s*\{(\w+)\}", table["help_html"])
        assert ("menu_options", "action_ask_admin") in paths
        wrong = [(menu, key) for menu, key in paths if STRINGS["en"][key] not in entries[menu]]
        assert not wrong, (language, wrong)


def test_source_uac_identity_is_explained_in_both_actions(window, monkeypatch):
    monkeypatch.setattr(elevation, "compiled", lambda: False)
    window.retranslate()
    for key in ("elevate", "ask_admin"):
        assert "Windows UAC displays Python" in window._actions[key].toolTip()
    monkeypatch.setattr(elevation, "compiled", lambda: True)
    window.retranslate()
    assert "Windows UAC displays Python" not in window._actions["elevate"].toolTip()


def test_restarting_passes_the_folder_and_a_declined_prompt_keeps_this_copy(
        window: MainWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    asked: list[list[str]] = []
    monkeypatch.setattr(elevation, "relaunch_elevated", lambda arguments: asked.append(arguments) or False)
    window._last_path = str(tmp_path)
    window.restart_as_admin()
    assert len(asked) == 1
    assert workspace_state(asked[0]) == WorkspaceState((str(tmp_path),), options=(window._scan_options(),))
    assert window.statusBar().currentMessage() == "FileTree is still running without administrator rights."
    closed: list[bool] = []
    monkeypatch.setattr(window, "close", lambda: closed.append(True))
    monkeypatch.setattr(elevation, "relaunch_elevated", lambda _arguments: True)
    window.restart_as_admin()
    assert closed == [True]


def test_denied_folders_bring_the_offer_to_the_problems_tab(window: MainWindow, qapp: QApplication,
                                                            sample_tree: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    locked = str(sample_tree / "photos")
    real_listing = scanner.MountSurvey.listing

    def listing(self, path: str, snapshot: bytes):
        if path == locked:
            raise PermissionError(13, "Access is denied")
        return real_listing(self, path, snapshot)

    monkeypatch.setattr(scanner.MountSurvey, "listing", listing)
    window.start_scan(str(sample_tree))
    deadline = time.monotonic() + 10
    while window.results.outcome is None:
        assert time.monotonic() < deadline
        qapp.processEvents()
        time.sleep(0.01)
    bar = window.results._problems_bar
    assert not bar.isHidden(), "shown on the Problems tab (a tab that is not current hides its page, not the bar)"
    requested: list[bool] = []
    asked: list[list[str]] = []
    monkeypatch.setattr(elevation, "relaunch_elevated", lambda arguments: asked.append(arguments) or False)
    window.results.elevate_requested.connect(lambda: requested.append(True))
    window.results._elevate_button.click()
    assert requested == [True]
    assert len(asked) == 1
    assert workspace_state(asked[0]) == WorkspaceState((str(sample_tree),), options=(window._scan_options(),))


def test_a_relaunched_copy_never_asks_again(monkeypatch: pytest.MonkeyPatch, qapp: QApplication) -> None:
    """Windows can start the copy without real rights (a restricted token): it must not restart forever."""
    monkeypatch.setattr(app, "wants_admin_prompt", lambda _settings: True)
    monkeypatch.setattr(elevation, "relaunch_elevated", lambda _arguments: pytest.fail("asked again"))
    # main() goes on to pace the workers for the rest of the process: keep that out of the test session,
    # or later tests' background workers wait at the window's gate (CI of PR #69, U-20261218-19).
    monkeypatch.setattr(app, "pace_workers", lambda: None)
    opened = []
    monkeypatch.setattr(app, "create_workspace", lambda *_args: opened.append(1) or pytest.skip("window opened"))
    with pytest.raises(pytest.skip.Exception):
        app.main(["C:\\data", elevation.RELAUNCHED])
    assert opened == [1]


def test_the_started_copy_carries_the_relaunch_flag_once(monkeypatch: pytest.MonkeyPatch) -> None:
    launched = []
    monkeypatch.setattr(elevation, "can_elevate", lambda: True)
    monkeypatch.setattr(elevation, "run_as_admin",
                        lambda _program, parameters, _folder: launched.append(parameters) or True)
    assert elevation.relaunch_elevated(["C:\\data"])
    assert elevation.relaunch_elevated(["C:\\data", elevation.RELAUNCHED])
    assert all(parameters.count(elevation.RELAUNCHED) == 1 for parameters in launched)
