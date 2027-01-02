"""A search launch stages text for review and follows only its own scan."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from test_gui import _wait, window as window  # noqa: PLC0414
from test_startup_scans import startup as startup  # noqa: PLC0414
from je_file_tree.core.search import FILES
from je_file_tree.gui import app, content_search, elevation
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CHART_TAB, SEARCH_TAB
from je_file_tree.gui.startup_search import SearchLaunch, startup_search

_OPEN = "--open-search"


def test_local_arguments_are_resolved_once_even_when_the_working_folder_changes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = [_OPEN, "建置 範例=1 #", "--name", "*.txt", "--contains=--x=1", "--encoding=CP_950", "--portable"]
    request = startup_search(first)
    assert request == SearchLaunch(str(tmp_path / "建置 範例=1 #"), "*.txt", "--x=1", "cp950")
    assert not list(tmp_path.iterdir())
    monkeypatch.chdir(tmp_path.parent)
    again = [*request.arguments(first), elevation.RELAUNCHED]
    assert "--portable" in again and startup_search(again) == request
    assert startup_search(["--portable", _OPEN, ".", "--contains", " "]).text == " "
    assert startup_search([_OPEN, "."]) == SearchLaunch(str(Path.cwd()))
    assert startup_search([_OPEN, ".", "--contains", "🐾" * 500]).text == "🐾" * 500


@pytest.mark.parametrize("args", [
    [], ["search"], ["a folder"], ["--background"], ["--portable", "--open-scans", "old.json"],
    ["--open-changes", "old.json", "today.json"], ["--restore-workspace={}"],
])
def test_existing_launches_are_untouched(args):
    assert startup_search(args) is None


@pytest.mark.parametrize("args", [
    [_OPEN], [_OPEN + "=root"], [_OPEN, ""], [_OPEN, '"'], [_OPEN, "  "], [_OPEN, "foo\0bar"],
    [_OPEN, "file:///home/logs"], [_OPEN, "https://example.invalid/logs"], [_OPEN, r"\\host\share\data"],
    [_OPEN, "//host/share"], [_OPEN, "--background"], ["other", _OPEN, "a"], [_OPEN, "a", "b"],
    [_OPEN, ".", "--background"], [_OPEN, ".", "--restore-workspace={}"], [_OPEN, ".", "--open-scans", "a.json"],
    ["--open-changes", "a.json", "b.json", _OPEN, "."], [_OPEN, ".", "--encoding=auto"],
    [_OPEN, ".", "--name="], [_OPEN, ".", "--name", "  "], [_OPEN, ".", "--contains"],
    [_OPEN, ".", "--contains="], [_OPEN, ".", "--name", "--contains=hi"], [_OPEN, ".", "--contains", "a\nb"],
    [_OPEN, ".", "--contains=a", "--contains", "b"], [_OPEN, ".", "--name=*.log", "--name=*.txt"],
    [_OPEN, ".", "--contains", "a", "--encoding", "unknown"], [_OPEN, ".", "--contains", "a", "--line-number"],
    [_OPEN, ".", "--contains", "🐾" * 500 + "z"], [_OPEN, ".", "--name", "n" * 32768],
    ["--name=x"], ["search", "Search", "--contains", "x"],
], ids=lambda args: " ".join(args)[:80])
def test_invalid_input_never_scans_the_search_word_or_prompts_for_elevation(startup, monkeypatch, args):
    _settings, events = startup
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, text: events.append(text))
    assert app.main(args) == 2
    assert events == ["configured", tr("search_startup_invalid"), "closed"]
    assert "je-file-tree-cli search" in events[1]


@pytest.fixture
def logs(tmp_path):
    directory = tmp_path / "建置 練習"
    (directory / "folder.log").mkdir(parents=True)
    (directory / "old.log").write_bytes(b"old")
    (directory / "new.log").write_bytes(b"ok\n" * 23000 + b"CACHE MISS\n")
    (directory / "notes.txt").write_bytes("第一行\r\n警告\r\n".encode("cp950"))
    return directory


def _finished(window, qapp):
    _wait(qapp, lambda: window.results.outcome is not None and not window.results.search.busy)
    return window.results.search


@pytest.mark.parametrize("case", [
    ("*.log", "CACHE MISS", "auto", 2, "new.log", 23001),
    ("ext:txt", "警告", "cp950", 1, "notes.txt", 2),
    ("", "CACHE MISS", "auto", 3, "new.log", 23001),
])
def test_enter_is_the_first_content_read(window, qapp, logs, monkeypatch, case):
    name, text, coding, candidates, hit, line = case
    reads = []
    original = content_search.search_contents

    def traced(files, term, **kwargs):
        reads.append((term, kwargs["encoding"]))
        return original(files, term, **kwargs)

    monkeypatch.setattr(content_search, "search_contents", traced)
    window.show()
    window.start_search(SearchLaunch(str(logs), name, text, coding))
    panel = _finished(window, qapp)
    assert window.results.tabs.currentIndex() == SEARCH_TAB
    assert panel.box.text() == name and panel.query().kind == FILES
    assert panel.model.rowCount() == candidates
    inside = panel.contents
    assert inside.box.text() == text and inside.encoding.currentData() == coding
    assert window.focusWidget() is inside.box and inside.button.isEnabled()
    assert inside.note.text() == tr("contents_prepared") and not reads
    QTest.keyClick(inside.box, Qt.Key.Key_Return)
    _wait(qapp, lambda: inside.worker is None)
    assert reads == [(text, coding)]
    assert [item.name for item in panel.model.rows()] == [hit]
    assert inside.match_locations(panel.model.rows()) == [(str(logs / hit), line)]
    assert tr("contents_prepared") not in inside.note.text()


def test_empty_candidates_preserve_editable_text_but_cannot_start_a_read(window, qapp, logs):
    window.start_search(SearchLaunch(str(logs), "*.py", "CACHE MISS"))
    panel = _finished(window, qapp)
    inside = panel.contents
    assert not inside.isHidden() and not inside.button.isEnabled()
    inside.start()
    assert inside.worker is None
    panel.box.setText("*.log")
    panel.rerun()
    _wait(qapp, lambda: not panel.busy)
    assert inside.button.isEnabled() and inside.box.text() == "CACHE MISS"
    assert inside.worker is None and panel.model.rowCount() == 2


def test_metadata_only_uses_normal_name_search(window, qapp, logs):
    window.show()
    window.start_search(SearchLaunch(str(logs), "*.log"))
    panel = _finished(window, qapp)
    assert window.results.tabs.currentIndex() == SEARCH_TAB and window.focusWidget() is panel.box
    assert panel.box.selectedText() == "*.log" and panel.model.rowCount() == 3
    assert not panel.contents.box.text()


@pytest.mark.parametrize("change", ["replace", "navigate", "fail"])
def test_request_never_transfers_to_a_different_scan_or_navigation(window, qapp, logs, monkeypatch, change):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: errors.append(1))
    target = logs / "gone" if change == "fail" else logs
    window.start_search(SearchLaunch(str(target), "*.log", "CACHE MISS"))
    if change == "navigate":
        window.results.tabs.setCurrentIndex(CHART_TAB)
    else:
        if change == "fail":
            _wait(qapp, lambda: errors)
        window.start_scan(str(logs))
    panel = _finished(window, qapp)
    assert window.results.tabs.currentIndex() != SEARCH_TAB and not window._home_target
    assert not panel.box.text() and not panel.contents.box.text()


def test_stop_discards_the_request_before_any_scan_result_arrives(window, qapp, logs):
    window.start_search(SearchLaunch(str(logs), "*.log", "CACHE MISS"))
    assert window._home_target
    window.stop_scan()
    assert not window._home_target
    _wait(qapp, lambda: window._worker is None)
    assert not window.results.search.contents.box.text()


def test_approved_restart_keeps_absolute_folder_and_unchanged_filters(qapp, monkeypatch, tmp_path):
    settings = QSettings(str(tmp_path / "launch.ini"), QSettings.Format.IniFormat)
    args = [_OPEN, "Search", "--name", "*.log", "--contains", "CACHE MISS"]
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app, "wants_admin_prompt", lambda *_args: True)
    monkeypatch.setattr(elevation, "relaunch_elevated", lambda argv: calls.append(argv) or True)
    assert app._launch(qapp, args, settings, None) == 0
    monkeypatch.chdir(tmp_path.parent)
    assert startup_search(calls[0]) == SearchLaunch(str(tmp_path / "Search"), "*.log", "CACHE MISS")
