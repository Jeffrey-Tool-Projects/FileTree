"""Build limit files round-trip between the GUI and CLI without replacing any of the inputs."""

from pathlib import Path
import threading

import pytest
from PySide6.QtCore import QThread, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from test_gui import _wait
from test_live_growth import panel as panel  # noqa: PLC0414 - shared comparison fixtures
from test_saved_changes import _click, open_dialog as open_dialog, scans as scans  # noqa: PLC0414
from test_saved_growth import editor as editor  # noqa: PLC0414
from je_file_tree import cli
from je_file_tree.core.growth_input import parse_limits
from je_file_tree.gui import growth_files, live_growth
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.saved_growth import SavedGrowthDialog


def _load(editor, path, qapp, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    assert editor.files.load.isEnabled()
    editor.files.load.trigger()
    assert not editor.apply.isEnabled() and not editor.files.load.isEnabled()
    _wait(qapp, lambda: editor._transfer is None)


def _save(editor, path, qapp, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    assert editor.files.save.isEnabled()
    editor.files.save.trigger()
    assert not editor.apply.isEnabled() and not editor.files.save.isEnabled()
    _wait(qapp, lambda: editor._transfer is None)


def test_open_undo_redo_save_and_run_the_same_limits(qapp, editor, scans, tmp_path, monkeypatch, capsys):
    path = tmp_path / "開啟.txt"
    path.write_bytes("\ufeff500\r\nStrasse/2026=1KiB\r\n".encode())
    editor.show()
    assert not editor.files.save.isEnabled()
    editor.editor.setPlainText("2KiB")
    _load(editor, path, qapp, monkeypatch)
    assert editor.preview.text == "500\nStrasse/2026=1KiB\n"
    assert [item.over_by for item in editor.preview.checks] == [100, 1976]
    assert [item.change for item in editor.reverse] == [-600, -3000]
    assert editor.files.save.isEnabled() and not editor.editor.isReadOnly()
    assert tr("growth_loaded") in editor.status.text()
    editor.editor.undo()
    assert editor.preview.text == "2KiB" and editor.apply.isEnabled()
    editor.editor.redo()
    target = tmp_path / "copy.txt"
    _save(editor, target, qapp, monkeypatch)
    assert target.read_bytes() == editor.preview.text.encode()
    assert parse_limits(target.read_text("utf8")) == list(editor.preview.rules)
    before, after = (entry.source.path for entry in scans[:2])
    assert cli.main(["compare", before, after, "--growth-file", str(target)]) == cli.OVER_BUDGET
    assert not capsys.readouterr().err


@pytest.mark.parametrize("data", [b"\xff", b"\n\n", b"a=0\n\na=1", b"1KiB\n../x=7", "1\u2029x=1".encode(),
                                  "\ufeff\ufeffdist=2".encode(), "dir\u2028name=8".encode()])
def test_bad_file_keeps_both_the_text_and_measurements(data, qapp, editor, tmp_path, monkeypatch):
    path = tmp_path / "bad.txt"
    path.write_bytes(data)
    editor.editor.setPlainText("10")
    original = editor.preview
    _load(editor, path, qapp, monkeypatch)
    assert editor.preview is original and editor.editor.toPlainText() == "10"
    assert editor.apply.isEnabled() and editor.files.save.isEnabled()
    assert editor.preview.summary() != editor.status.text()
    assert editor.model.rows() == list(original.checks)


def test_file_size_failure_preserves_the_draft_and_shows_the_local_limit(qapp, editor, tmp_path, monkeypatch):
    path = tmp_path / "too-large.txt"
    path.write_bytes(b"500\n")
    monkeypatch.setattr("je_file_tree.core.growth_input.MAX_LIMIT_BYTES", 3)
    editor.editor.setPlainText("800")
    _load(editor, path, qapp, monkeypatch)
    assert editor.status.text() == tr("growth_file_unavailable")
    assert editor.preview.text == "800" and editor.apply.isEnabled()


def test_long_save_location_preserves_results_and_the_full_accessible_path(qapp, editor, monkeypatch):
    path = "C:/work/" + "long folder name/" * 200 + "A&B/growth-limits.txt"
    editor.resize(760, 510)
    editor.show()
    editor.editor.setPlainText("500\nStrasse=8")
    # The header posts its final widths before Qt lays out the horizontal scrollbar.
    for _ in range(3):
        qapp.processEvents()
    height = editor.table.viewport().height()

    def saved(worker, _task):
        worker.saved = True

    monkeypatch.setattr(growth_files.LimitFileWorker, "_save", saved)
    _save(editor, path, qapp, monkeypatch)
    qapp.processEvents()
    assert editor.table.viewport().height() >= height
    assert editor.status.accessibleDescription() == tr("growth_saved", path=path)
    assert "A&amp;B/" in editor.status.toolTip()
    first = editor.status.text()
    assert "…" in first and first.endswith("growth-limits.txt")
    editor.resize(1100, 510)
    qapp.processEvents()
    assert len(first) < len(editor.status.text())
    editor.editor.setPlainText("1GiB")
    assert not editor.status.toolTip() and editor.status.accessibleDescription() == editor.preview.summary()


def test_unicode_input_names_survive_a_file_round_trip(qapp, editor, tmp_path, monkeypatch):
    path, target = tmp_path / "before.txt", tmp_path / "after.txt"
    text = "NB\u00a0SP=2\nß/Å=12\n檔案=名稱=2"
    path.write_text(text, "utf8")
    _load(editor, path, qapp, monkeypatch)
    assert editor.preview.text == text and editor.preview.checks[0].path == "NB\u00a0SP"
    _save(editor, target, qapp, monkeypatch)
    assert target.read_bytes() == text.encode("utf-8")


def test_keyboard_file_actions_preserve_the_source_and_all_snapshots(qapp, editor, scans, tmp_path, monkeypatch):
    path = tmp_path / "limits.txt"
    path.write_bytes(b"Strasse=400")
    editor.show()
    editor.editor.setFocus()
    _wait(qapp, editor.editor.hasFocus)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    assert editor.files.load.shortcut().count() and editor.files.save.shortcut().count()
    QTest.keySequence(editor.editor, editor.files.load.shortcut())
    _wait(qapp, lambda: editor.preview.text == "Strasse=400")
    assert editor.preview.checks[0].over_by == 100
    alias = tmp_path / "renamed.txt"
    path.rename(alias)
    for protected in (Path(scans[0].source.path), Path(scans[1].source.path), alias):
        original = protected.read_bytes()
        _save(editor, protected, qapp, monkeypatch)
        assert editor.status.text() == tr("growth_output") and protected.read_bytes() == original
    target = tmp_path / "new.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    QTest.keySequence(editor.editor, editor.files.save.shortcut())
    _wait(qapp, lambda: editor._transfer is None and target.exists())
    assert target.read_bytes() == alias.read_bytes()
    QTest.keyClick(editor.editor, Qt.Key.Key_Escape)
    assert not editor.isVisible() and not editor.result()


def test_pair_protects_loaded_rules_across_swaps_and_other_pairs(qapp, scans, open_dialog, tmp_path, monkeypatch):
    path = tmp_path / "limits.txt"
    path.write_bytes(b"500\nStrasse=499")
    d = open_dialog(scans)

    def edit(dialog):
        _load(dialog, path, qapp, monkeypatch)
        _save(dialog, scans[2].source.path, qapp, monkeypatch)
        assert dialog.status.text() == tr("growth_output")
        return 1

    monkeypatch.setattr(SavedGrowthDialog, "exec", edit)
    d.limits.click()
    _click(qapp, d, d.swap)
    assert [r.change for r in d._request.growth.checks] == [-600, -500]
    assert d._request.growth.inputs[0].path == str(path.resolve())
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    _click(qapp, d, d.html)
    assert path.read_bytes() == b"500\nStrasse=499"
    d.after.setCurrentIndex(2)
    _click(qapp, d, d.apply)
    assert not d._request.growth.rules
    _click(qapp, d, d.csv)
    assert path.read_bytes() == b"500\nStrasse=499"


def test_live_rule_file_stays_protected_across_a_rescan(panel, qapp, tmp_path, monkeypatch):
    source = tmp_path / "growth.txt"
    source.write_text("dist=98", "utf8")
    panel.limits_button.click()
    dialog = panel._growth_dialog
    _load(dialog, source, qapp, monkeypatch)
    assert dialog.preview.checks[0].over_by == 2
    dialog.apply.click()
    _wait(qapp, lambda: panel._growth_dialog is None)
    panel.refresh()
    _wait(qapp, lambda: not panel.busy)
    assert any(item.path == str(source.resolve()) for item in panel.report_inputs())
    panel.stop_comparing()
    assert not panel.report_inputs()


@pytest.mark.parametrize("operation", ["read", "write"])
def test_closing_during_file_io_never_publishes_or_changes_the_draft(qapp, editor, tmp_path, monkeypatch, operation):
    path = tmp_path / "chosen.txt"
    path.write_bytes(b"500")
    editor.editor.setPlainText("700")
    editor.show()
    entered, stopped = threading.Event(), threading.Event()

    def delay(*args, cancel, **options):
        entered.set()
        if cancel.wait(4):
            stopped.set()
        return original(*args, cancel=cancel, **options)

    if operation == "read":
        original = growth_files.read_limits
        monkeypatch.setattr(growth_files, "read_limits", delay)
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
        editor.files.load.trigger()
    else:
        original = growth_files.export.write_bytes
        monkeypatch.setattr(growth_files.export, "write_bytes", delay)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
        editor.files.save.trigger()
    _wait(qapp, entered.is_set)
    assert editor.editor.isReadOnly() and not editor.apply.isEnabled()
    editor.accept()
    assert editor.isVisible()
    editor.reject()
    _wait(qapp, lambda: not editor.isVisible())
    assert stopped.is_set() and path.read_bytes() == b"500"
    assert editor.preview.text == "700" and not editor.result()
    assert not any(thread.isRunning() for thread in editor.findChildren(QThread))


@pytest.mark.parametrize("operation", ["read", "write"])
def test_picker_results_are_ignored_when_the_owner_closed(editor, tmp_path, monkeypatch, operation):
    target = tmp_path / "limits.txt"
    target.write_bytes(b"0")
    editor.editor.setPlainText("1GiB")

    def select(*_a):
        editor.reject()
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName" if operation == "read" else "getSaveFileName", select)
    action = editor.files.load if operation == "read" else editor.files.save
    action.trigger()
    assert editor._closed and editor._transfer is None and editor.preview.text == "1GiB"
    assert target.read_bytes() == b"0"


def test_large_paste_and_reversal_run_off_the_gui_and_reject_late_invalid_lines(editor, qapp, monkeypatch):
    invocations = []
    original = live_growth.parse_limits

    def parse(*args, **kwargs):
        invocations.append(threading.current_thread() is threading.main_thread())
        return original(*args, **kwargs)

    monkeypatch.setattr(live_growth, "parse_limits", parse)
    text = "Strasse=400\n" + "".join(f"module-{i}/dist=128KiB\n" for i in range(999))
    editor.editor.setPlainText(text)
    assert not editor.files.load.isEnabled() and not editor.apply.isEnabled()
    _wait(qapp, editor.apply.isEnabled)
    assert len(editor.reverse) == len(editor.preview.checks) == 1000
    assert editor.reverse[0].change == -500 and editor.preview.checks[0].over_by == 100
    editor.editor.setPlainText(text + "Strasse=0")
    _wait(qapp, editor.files.load.isEnabled)
    assert editor.status.text() == tr("saved_limit_duplicate", line=1001)
    assert not editor.preview.rules and not editor.reverse and not editor.apply.isEnabled()
    assert invocations == [False, False]
    editor.editor.setPlainText(text)
    editor.editor.setPlainText("0")
    assert editor.apply.isEnabled() and editor.preview.text == "0" and not editor._lookup._timer.isActive()
