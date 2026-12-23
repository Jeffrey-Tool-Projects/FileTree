"""The notice after an error and the report: shown, editable, private by default, never sent."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QSettings, QtMsgType, qWarning

from je_file_tree.core.run_log import current_run
from je_file_tree.gui import diagnostics, problem_report
from je_file_tree.gui.app import create_workspace
from je_file_tree.gui.i18n import LANGUAGES, set_language
from test_gui import _wait, window as window  # noqa: PLC0414 - shared fixture

_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def recording(tmp_path: Path, monkeypatch, qapp):
    made = diagnostics.Diagnostics(tmp_path / "logs")
    assert made.start()
    monkeypatch.setattr(diagnostics, "_CURRENT", [made])
    yield made
    made.end()
    made.log.close()


@pytest.fixture
def workspace(qapp, tmp_path: Path):
    settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    made = create_workspace(settings)
    yield made
    made.close()
    _wait(qapp, lambda: made._close_ready)
    set_language("en")


def _fail(recording: diagnostics.Diagnostics, text: str) -> None:
    try:
        raise OSError(text)
    except OSError as error:
        recording.log.error(type(error), error, error.__traceback__, "thread test")


def test_an_error_offers_the_report_in_the_status_bar_without_a_dialog(recording, workspace, qapp) -> None:
    recording.attach(workspace)
    assert workspace.current._problem_notice is None
    _fail(recording, "cannot read")
    _wait(qapp, lambda: workspace.current._problem_notice is not None)
    notice = workspace.current._problem_notice
    assert not notice.isHidden() and "error" in notice.text() and "View report" in notice.accessibleName()
    workspace.current.change_language("zh-TW")
    assert "檢視報告" in notice.text()
    notice.linkActivated.emit("report")
    assert notice.isHidden()
    dialog, = workspace.current.findChildren(problem_report.ProblemReportDialog)
    assert "cannot read" in dialog.text.toPlainText() and not dialog.isModal()
    dialog.close()


def test_the_next_start_says_that_the_last_run_ended_by_an_error(tmp_path: Path, workspace) -> None:
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "run-20260101T000000000000-1.log").write_text(
        "00:00:00 == started\n00:00:01 == unhandled error in thread MainThread\nRuntimeError: boom\n", encoding="utf-8")
    following = diagnostics.Diagnostics(tmp_path / "logs")
    try:
        assert following.start() and following.crashed
        following.attach(workspace)
        assert "last time" in workspace.current._problem_notice.text()
    finally:
        following.end()
        following.log.close()
    calm = diagnostics.Diagnostics(tmp_path / "logs")
    try:
        assert calm.start() and not calm.crashed, "one notice per crash"
    finally:
        calm.end()
        calm.log.close()


def test_qt_warnings_are_recorded_and_the_handler_is_put_back(recording) -> None:
    qWarning("odd layout")
    assert "Qt warning: odd layout" in current_run(recording.log).text
    recording._message(QtMsgType.QtDebugMsg, None, "chatter")
    assert "chatter" not in current_run(recording.log).text


def test_paths_and_names_appear_only_when_asked_for(recording, window, monkeypatch) -> None:
    monkeypatch.setattr("je_file_tree.core.run_log._personal", lambda: ["marianne"])
    _fail(recording, "cannot open C:\\Users\\marianne\\diary.docx for marianne")
    window.settings.setValue("exclusions", ["C:\\Private place"])
    window.settings.setValue("gentle_scan", True)
    dialog = problem_report.ProblemReportDialog(window.settings, window)
    shown = dialog.text.toPlainText()
    assert "cannot open <path>" in shown and "marianne" not in shown and "diary" not in shown
    assert "gentle_scan=True" in shown and "Private place" not in shown and "exclusions" not in shown
    dialog.private.setChecked(True)
    assert "diary.docx" in dialog.text.toPlainText() and "Private place" not in dialog.text.toPlainText()
    dialog.close()


def test_saving_and_copying_use_the_edited_text(recording, window, tmp_path, monkeypatch, qapp) -> None:
    dialog = problem_report.ProblemReportDialog(window.settings, window)
    dialog.text.setPlainText("only this")
    target = tmp_path / "報告.txt"
    monkeypatch.setattr(problem_report.QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    dialog.save()
    assert target.read_text(encoding="utf-8") == "only this" and str(target) in dialog.status.text()
    dialog.copy()
    assert qapp.clipboard().text() == "only this"
    warned = []
    monkeypatch.setattr(problem_report.QMessageBox, "warning", lambda *args: warned.append(args[2]))
    monkeypatch.setattr(problem_report.QFileDialog, "getSaveFileName", lambda *_args: (str(tmp_path / "no" / "x"), ""))
    dialog.save()
    assert len(warned) == 1
    dialog.close()


def test_the_report_page_opens_only_on_request_and_carries_nothing(recording, window, monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(problem_report.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    dialog = problem_report.ProblemReportDialog(window.settings, window)
    assert opened == []
    dialog.issue_button.click()
    assert opened == [problem_report.ISSUE_URL] and "body" not in opened[0]
    dialog.close()


@pytest.mark.parametrize("language", list(LANGUAGES))
def test_the_report_opens_in_every_language_without_a_log(window, language) -> None:
    window.change_language(language)
    window._actions["problem_report"].trigger()
    dialog, = window.findChildren(problem_report.ProblemReportDialog)
    assert "FileTree" in dialog.text.toPlainText() and dialog.windowTitle()
    dialog.close()
    window.change_language("en")


def test_the_real_entry_point_records_a_run_and_its_failure(tmp_path: Path) -> None:
    """The whole program in its own process with a portable data folder: once closed, once broken."""
    code = ("import sys; from pathlib import Path; from PySide6.QtCore import QTimer; "
            "from je_file_tree.gui import app, portable, diagnostics; "
            f"diagnostics.log_folder = lambda: Path({str(tmp_path / 'logs')!r}); "
            "from PySide6.QtCore import QSettings; "
            f"portable.configure = lambda _p: QSettings({str(tmp_path / 's.ini')!r}, QSettings.Format.IniFormat); "
            "original = app.create_workspace\n"
            "def make(*args):\n"
            "    if 'break' in sys.argv: raise RuntimeError('no window')\n"
            "    made = original(*args)\n"
            "    made.start_services = lambda: QTimer.singleShot(300, made.close)\n"
            "    return made\n"
            "app.create_workspace = make\n"
            "sys.exit(app.main(['--background'] if 'hidden' in sys.argv else []))")
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(_ROOT)}
    for argument, crashed in (("close", False), ("break", True)):
        subprocess.run([sys.executable, "-c", code, argument], cwd=tmp_path, env=environment,  # noqa: S603
                       capture_output=True, check=False, timeout=60)
        newest = max((tmp_path / "logs").iterdir(), key=lambda path: path.name)
        text = newest.read_text(encoding="utf-8")
        assert ("== closed normally" in text) is not crashed, text
        assert ("no window" in text) is crashed
        time.sleep(0.01)
