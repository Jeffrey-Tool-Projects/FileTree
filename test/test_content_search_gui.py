"""The Search tab narrows its matches to files with a text, keeps that list through refreshes and stops on request."""

import threading

import pytest

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.gui import content_search as module, i18n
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

    def slow(files, text, *, cancel, progress, encoding, capture):
        entered.set()
        while not release.wait(.01) and not cancel.is_set():
            pass
        return original(files, text, cancel=cancel, progress=progress, encoding=encoding, capture=capture)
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


@pytest.mark.parametrize("edit", ["clear", "text", "encoding"])
def test_editing_contents_disarms_pending_results_and_restores_full_export(window, qapp, folder, monkeypatch, edit):
    entered, release = _held(monkeypatch)
    search = _searched(window, qapp, folder)
    panel = search.contents
    panel.box.setText("needle")
    panel.start()
    _wait(qapp, entered.is_set)
    worker = panel.worker
    if edit == "clear":
        panel.box.clear()
    elif edit == "text":
        panel.box.setText("different")
    else:
        panel.encoding.setCurrentIndex(panel.encoding.findData("cp950"))
    assert worker.cancel.is_set() and panel.worker is None
    release.set()
    _wait(qapp, lambda: worker not in panel._running)
    assert panel.note.isHidden() and panel.all_button.isHidden()
    assert len(_listed(search)) == search.export_all._result.count == 5


def test_manual_big5_changes_both_results_and_exports_and_survives_retranslation(window, qapp, folder):
    (folder / "old.log").write_bytes("警".encode("cp950"))
    (folder / "new.log").write_bytes("警".encode("utf-8-sig"))
    search = _searched(window, qapp, folder, "*.log")
    panel = search.contents
    assert panel.encoding.currentData() == "auto"
    _look_for(search, qapp, "警")
    assert _listed(search) == ["new.log"] and search.export_all._result.count == 1
    panel.encoding.setCurrentIndex(panel.encoding.findData("big5"))
    assert panel.note.isHidden() and panel.all_button.isHidden()
    assert _listed(search) == ["new.log", "old.log"] and search.export_all._result.count == 2
    _look_for(search, qapp, "警")
    assert _listed(search) == ["new.log", "old.log"] and "Big5" in panel.note.text()
    original = i18n.current_language()
    try:
        for language in i18n.LANGUAGES:
            i18n.set_language(language)
            panel.retranslate()
            assert panel.encoding.currentData() == "big5"
            assert panel.encoding.accessibleName() == i18n.tr("contents_encoding_name")
            assert panel.encoding.toolTip() == i18n.tr("contents_encoding_help")
            assert "Big5" in panel.note.text() and not panel.all_button.isHidden()
            assert [panel.encoding.itemData(i) for i in range(panel.encoding.count())] == list(module.ENCODINGS)
            assert all(panel.encoding.itemText(i) for i in range(panel.encoding.count()))
    finally:
        i18n.set_language(original)
        panel.retranslate()
    panel.box.setText("updated")
    assert panel.note.isHidden() and panel.all_button.isHidden()
    assert panel.encoding.currentData() == "big5"


def test_manual_encoding_shows_the_unreadable_count_and_a_hint(window, qapp, folder):
    (folder / "wrong.log").write_bytes(b"\xff\xaf")
    (folder / "ok.log").write_bytes(b"needle")
    search = _searched(window, qapp, folder, "*.log")
    panel = search.contents
    panel.encoding.setCurrentIndex(panel.encoding.findData("utf-8"))
    _look_for(search, qapp, "needle")
    assert _listed(search) == ["ok.log"] and search.export_all._result.count == 1
    assert "1 that could not be read" in panel.note.text()
    assert i18n.tr("contents_encoding_error") in panel.note.text()
    assert "UTF-8" in panel.note.text()
    panel.all_button.click()
    assert _listed(search) == ["ok.log", "wrong.log"] and panel.encoding.currentData() == "utf-8"


@pytest.mark.parametrize("action", ["complete", "stop", "edit", "rerun"])
def test_refresh_neither_reopens_files_nor_publishes_stale_rows(window, qapp, folder, monkeypatch, action):
    search = _searched(window, qapp, folder)
    panel = search.contents
    started, finish = threading.Event(), threading.Event()
    caller, original = threading.current_thread(), module.search_contents
    rank, threads, reads = module.file_result, [], []

    def read(files, *args, **kwargs):
        reads.append(threading.current_thread())
        assert iter(files) is files
        return original(files, *args, **kwargs)

    def controlled(files, limit, cancel, *, within):
        threads.append(threading.current_thread())
        if within is not None:
            started.set()
            while not finish.wait(.01) and not cancel.is_set():
                pass
        return rank(files, limit, cancel, within=within)

    monkeypatch.setattr(module, "file_result", controlled)
    monkeypatch.setattr(module, "search_contents", read)
    _look_for(search, qapp, "needle")
    first = search.export_all._result
    assert first.count == 2 and first.rows.nodes is panel._found.matches.files
    assert panel.narrowed(search._matches) is first
    assert len(threads) == 1
    root = window.results.tree_model.root
    root.children.remove(next(node for node in search.model.rows() if node.name == "one.txt"))
    search.rerun()
    try:
        _wait(qapp, started.is_set)
        assert panel.refreshing and search.busy
        assert search.export_all._result is None and not _listed(search)
        previous = panel.worker
        if action == "stop":
            panel.button.click()
        elif action == "edit":
            panel.box.setText("fresh")
        elif action == "rerun":
            search.rerun()
            _wait(qapp, lambda: panel.worker is not previous)
        if action != "complete":
            assert previous.cancel.is_set()
    finally:
        finish.set()
    _wait(qapp, lambda: not search.busy and not panel._running)
    assert len(reads) == 1 and caller not in threads and caller not in reads
    if action in ("complete", "rerun"):
        assert _listed(search) == ["three.txt"]
        assert "changed since" in panel.note.text()
    else:
        assert len(_listed(search)) == 4
    assert search.export_all._result is search._result
    assert sorted(node.name for node in search._result.rows.nodes) == _listed(search)


def test_stop_during_candidate_count_never_reads_a_file(window, qapp, folder, monkeypatch):
    search = _searched(window, qapp, folder)
    panel = search.contents
    entered = threading.Event()
    reads = []

    def count(nodes, cancel):
        entered.set()
        cancel.wait(5)
        yield nodes[0]

    monkeypatch.setattr(module, "file_candidates", count)
    monkeypatch.setattr(module, "search_contents", lambda *a, **kw: reads.append(True))
    panel.box.setText("needle")
    panel.start()
    _wait(qapp, entered.is_set)
    panel.stop()
    _wait(qapp, lambda: not panel._running)
    assert not reads
    assert len(_listed(search)) == search.export_all._result.count == 5
