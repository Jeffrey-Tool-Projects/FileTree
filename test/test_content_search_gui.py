"""The Search tab narrows its matches to files with a text, keeps that list through refreshes and stops on request."""

import threading

import pytest

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.gui import content_search as module
from je_file_tree.gui.content_search import ContentWorker
from je_file_tree.gui.task_sources import feed_for


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "scan"
    (root / "notes").mkdir(parents=True)
    (root / "one.txt").write_bytes(b"the needle is here" + b" " * 900)
    (root / "two.txt").write_bytes(b"nothing")
    (root / "notes" / "three.txt").write_bytes(b"NEEDLE")
    (root / "notes" / "four.txt").write_bytes(b"\0\1\2needle")
    return root


def _searched(window, qapp, folder, text="*"):
    _scanned(window, qapp, folder)
    search = window.results.search
    search.box.setText(text)
    search.rerun()
    _wait(qapp, lambda: not search.busy)
    return search


def _look_for(search, qapp, text):
    search.contents.box.setText(text)
    search.contents.button.click()
    _wait(qapp, lambda: search.contents.worker is None)


def _listed(search):
    return sorted(node.name for node in search.model.rows())


def test_the_list_keeps_only_files_with_the_text_and_says_what_was_left_out(window, qapp, folder):
    search = _searched(window, qapp, folder)
    contents = search.contents
    assert not contents.isHidden() and contents.all_button.isHidden()
    _look_for(search, qapp, "Needle")
    assert _listed(search) == ["one.txt", "three.txt"]
    note = contents.note.text()
    assert "2 of 4 files contain “Needle”" in note and "1 that are not text" in note and "Folders" in note
    assert search._result.count == 2 and len(search.export_all._result.rows.nodes) == 2  # the export follows the list
    contents.all_button.click()
    assert len(_listed(search)) == 5 and contents.note.isHidden()


def test_there_is_nothing_to_look_inside_without_matches(window, qapp, folder):
    assert window.results.search.contents.isHidden()
    search = _searched(window, qapp, folder, "no such name")
    assert search.contents.isHidden()
    search.contents.box.setText("needle")
    search.contents.start()
    assert search.contents.worker is None


def test_the_same_search_again_keeps_the_narrowed_list_without_what_left(window, qapp, folder):
    search = _searched(window, qapp, folder)
    _look_for(search, qapp, "needle")
    root = window.results.tree_model.root
    gone = next(node for node in search.model.rows() if node.name == "one.txt")
    root.children.remove(gone)
    search.rerun()
    _wait(qapp, lambda: not search.busy)
    assert _listed(search) == ["three.txt"] and "changed since" in search.contents.note.text()
    search.box.setText("t")  # another search: everything it finds is shown
    _wait(qapp, lambda: not search.busy and search._matches is not None)
    assert "two.txt" in _listed(search) and search.contents.note.isHidden()
    assert search.contents.box.text() == "needle"


def test_clearing_the_text_shows_every_match_again(window, qapp, folder):
    search = _searched(window, qapp, folder)
    _look_for(search, qapp, "needle")
    search.contents.box.clear()
    assert len(_listed(search)) == 5


def _held(monkeypatch):
    """Hold the reading until the event is set; stopping still gets through."""
    entered, release, original = threading.Event(), threading.Event(), module.search_contents

    def slow(files, text, *, cancel, progress):
        entered.set()
        while not release.wait(.01) and not cancel.is_set():
            pass
        return original(files, text, cancel=cancel, progress=progress)
    monkeypatch.setattr(module, "search_contents", slow)
    return entered, release


def test_stop_keeps_all_matches_and_drops_a_late_answer(window, qapp, folder, monkeypatch):
    entered, _release = _held(monkeypatch)
    search = _searched(window, qapp, folder)
    search.contents.box.setText("needle")
    search.contents.start()
    _wait(qapp, entered.is_set)
    worker = search.contents.worker
    assert search.contents.button.text() == "Stop"
    assert any(task.kind == "tab_search" for task in _tasks(window))
    search.contents.button.click()
    _wait(qapp, lambda: worker not in search.contents._running)
    assert len(_listed(search)) == 5 and "Stopped" in search.contents.note.text()


def _tasks(window):
    feed = feed_for(window)
    feed.sync()
    return feed.registry.snapshot()


@pytest.mark.parametrize("ending", ["operation", "scan", "typing"])
def test_operations_scans_and_other_searches_stop_the_reading(window, qapp, folder, monkeypatch, ending):
    entered, _release = _held(monkeypatch)
    search = _searched(window, qapp, folder)
    search.contents.box.setText("needle")
    search.contents.start()
    _wait(qapp, entered.is_set)
    worker = search.contents.worker
    if ending == "operation":
        assert worker in window.pending_source_workers()  # the operation waits for it, so it must end soon
    elif ending == "scan":
        window.start_scan(str(folder))
    else:
        search.box.setText("two")
    assert worker.cancel.is_set() and search.contents.worker is None
    _wait(qapp, lambda: worker not in search.contents._running)
    _wait(qapp, lambda: window._worker is None and not search.busy)


def test_a_refresh_during_the_reading_is_mentioned(window, qapp, folder, monkeypatch):
    entered, release = _held(monkeypatch)
    search = _searched(window, qapp, folder)
    search.contents.box.setText("needle")
    search.contents.start()
    _wait(qapp, entered.is_set)
    search.rerun()
    _wait(qapp, lambda: not search.busy)
    assert search.contents.worker is not None
    release.set()
    _wait(qapp, lambda: search.contents.worker is None)
    assert _listed(search) == ["one.txt", "three.txt"] and "changed since" in search.contents.note.text()


def test_an_error_while_reading_does_not_leave_the_page_waiting(window, qapp, folder, monkeypatch):
    monkeypatch.setattr(ContentWorker, "run", lambda _self: None)  # ends without an answer, as after an error
    search = _searched(window, qapp, folder)
    _look_for(search, qapp, "needle")
    assert len(_listed(search)) == 5 and "Stopped" in search.contents.note.text()
    assert search.contents.button.text() == "Search inside files"
