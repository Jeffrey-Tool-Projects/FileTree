"""The direct comparison form accepts a whole pair or no pair, independently of workspace startup."""

import json
from pathlib import Path
import threading

import pytest
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QProgressDialog, QPushButton

from test_gui import _wait
from test_scan_overview import _save
from test_startup_scans import startup as startup  # noqa: PLC0414 - same standalone startup guards
from je_file_tree.core import export
from je_file_tree.core.formatting import DECIMAL, size_base
from je_file_tree.core.growth_input import MAX_LIMIT_BYTES
from je_file_tree.gui import app, startup_changes as direct
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.report_output import checked_report
from je_file_tree.gui.saved_changes import SavedChangesDialog
from je_file_tree.gui.saved_growth import SavedGrowthDialog
from je_file_tree.gui.scan_overview import ScanOverviewDialog


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    scans = tmp_path / "快照 75%"
    scans.mkdir()
    first = _save(scans / "old #1.json", {"out": 10, "keep": 5})
    second = _save(scans / "today.JSON", {"out": 25})
    limits = scans / "上限 = #2.txt"
    limits.write_text("9\nout=10\nkeep=0\nmissing=0\n", encoding="utf-8-sig", newline="\r\n")
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(scans))
    monkeypatch.setattr(ScanOverviewDialog, "exec", lambda _self: pytest.fail("unexpected overview"))
    return first, second, limits


def _argv(first, second, limits=None):
    args = ["--open-changes", str(first), str(second)]
    if limits is not None:
        args += ["--growth-file", str(limits)]
    return args


def test_direct_changes_preserves_names_and_order_without_a_disk_probe(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    files = ["new #2.json", "舊目錄/old.json", "資料/rules =1"]
    expected = direct.ChangeLaunch(*(str(tmp_path / name) for name in files))
    assert direct.startup_changes(["--portable", *_argv(*files)]) == expected
    assert direct.startup_changes([*_argv(*files[:2]), "--growth-file=" + files[-1], "--portable"]) == expected
    assert direct.startup_changes(["--open-scans", *files[:2]]) is None
    assert direct.startup_changes(["--background"]) is None
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("args", [
    ["--open-changes"], ["--open-changes=old.json"], ["--open-changes", "first.json"],
    ["folder", *_argv("first.json", "two.json")], _argv("a.json", "two.csv"),
    _argv("first.json", "https://example.invalid/a.json"), _argv("a.json", "//host/share/b.json"),
    [*_argv("a.json", "b.json"), "c.json"], [*_argv("a.json", "b.json"), "--background"],
    [*_argv("a.json", "b.json"), "--growth-file"], [*_argv("a.json", "b.json"), "--growth-file="],
    _argv("a.json", "b.json", ""), _argv("a.json", "b.json", "a\0b.txt"),
    _argv("a.json", "b.json", "https://example.invalid/rules"),
    _argv("a.json", "b.json", r"\\host\share\rules"), _argv("a.json", "b.json", "file:///home/rules"),
    _argv("a.json", "b.json", "--background"), [*_argv("a.json", "b.json", "a.txt"), "--growth-file", "b.txt"],
    ["--open-scans", "a.json", "b.json", "--growth-file", "rules"], ["--growth-file", "rules"],
])
def test_malformed_arguments_never_reach_the_workspace_or_an_import(startup, monkeypatch, args):
    _settings, events = startup
    monkeypatch.setattr(app.QMessageBox, "warning", lambda _parent, _title, text: events.append(text))
    assert app.main(args) == 2
    assert events == ["configured", tr("changes_startup_invalid"), "closed"]


@pytest.mark.parametrize("with_limits", [False, True])
def test_direct_window_has_the_prepared_pair_at_first_preview(
        startup, inputs, qapp, tmp_path, monkeypatch, with_limits):
    first, second, limits = inputs
    files = inputs if with_limits else (first, second)
    _settings, events = startup
    saved_base = size_base()
    originals = {file: file.read_bytes() for file in inputs}
    target = tmp_path / "pair.html"

    def clear(editor):
        assert editor.editor.source() == "9\nout=10\nkeep=0\nmissing=0\n"
        editor.editor.clear()
        editor.accept()
        return editor.result()

    def review(dialog):
        dialog.show()
        _wait(qapp, lambda: dialog._current is None)
        assert dialog.parentWidget() is None and dialog.model.unit == "MB" and size_base() == DECIMAL
        assert [item.label for item in dialog._scans] == [first.stem, second.stem]
        assert dialog._request is not None and dialog._request.preview is not None
        assert {row.path: row.change for row in dialog.model.rows()} == {"": 10, "out": 15, "keep": -5}
        preview = dialog._request.growth
        assert [row.over_by for row in preview.checks] == ([1, 5, 0, None] if with_limits else [])
        assert {Path(item.path) for item in dialog._comparison_inputs()} == set(files)
        dialog._start(str(target), html="full")
        _wait(qapp, lambda: dialog._current is None)
        results = target.read_text(encoding="utf-8")
        assert ("missing" in results) == with_limits
        if with_limits:
            dialog.swap.click()
            _wait(qapp, lambda: dialog._current is None)
            assert [row.change for row in dialog._request.growth.checks] == [-10, -15, 5, None]
            dialog.swap.click()
            _wait(qapp, lambda: dialog._current is None)
            assert dialog._request.growth == preview
            dialog.limits.click()
            assert not dialog._request.growth.rules
            alias = tmp_path / "report.html"
            alias.hardlink_to(limits)
            for path in (*inputs, alias):
                with pytest.raises(export.ReportTargetError):
                    checked_report(str(path), dialog._comparison_inputs())
        events.append("pair")
        dialog.reject()
        return 0

    monkeypatch.setattr(SavedGrowthDialog, "exec", clear)
    monkeypatch.setattr(SavedChangesDialog, "exec", review)
    assert app.main(_argv(*files)) == 0
    assert size_base() == saved_base
    assert {file: file.read_bytes() for file in inputs} == originals
    assert events == ["configured", "paced", "pair", "closed"]


@pytest.mark.parametrize("problem", [
    "first", "second", "absent", "blank", "encoding", "oversize", "line", "partial", "combined", "mixed",
    "outside-before", "outside-after", "outside-limits", "invalid-root",
])
def test_open_failures_name_the_problem_and_never_drop_the_limits(
        startup, inputs, tmp_path, monkeypatch, problem):
    first, second, limits = inputs
    seen = []
    culprit = limits
    expected = ""
    if problem in ("first", "second"):
        culprit = first if problem == "first" else second
        culprit.write_text("{", encoding="utf-8")
    elif problem == "absent":
        limits = culprit = first.parent / "missing.txt"
    elif problem in ("blank", "encoding", "oversize", "line"):
        _break_limits(problem, limits)
        if problem == "line":
            expected = tr("saved_limit_duplicate", line=3)
    elif problem in ("partial", "combined", "mixed"):
        culprit, expected = _break_pair(problem, inputs)
    elif problem.startswith("outside"):
        position = ["outside-before", "outside-after", "outside-limits"].index(problem)
        culprit = tmp_path / inputs[position].name
        culprit.write_bytes(inputs[position].read_bytes())
        changed = list(inputs)
        changed[position] = culprit
        first, second, limits = changed
    else:
        monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", ".")
        culprit, expected = None, "FILETREE_SCAN_INPUT_ROOT"

    def show(box):
        assert box.textFormat() == Qt.TextFormat.PlainText
        seen.append(box.text())
        return 0

    monkeypatch.setattr(app.QMessageBox, "exec", show)
    monkeypatch.setattr(SavedChangesDialog, "exec", lambda _dialog: pytest.fail("invalid pair displayed"))
    assert app.main(_argv(first, second, limits)) == 3
    assert len(seen) == 1 and tr("changes_startup_failed") in seen[0] and expected in seen[0]
    if culprit is not None:
        assert str(culprit) in seen[0]
    assert "secret-rule" not in seen[0]


def _break_limits(problem, limits):
    if problem == "oversize":
        with limits.open("wb") as stream:
            stream.truncate(MAX_LIMIT_BYTES + 1)
        return
    limits.write_bytes({"line": b"secret-rule=1\n\nsecret-rule=2", "encoding": b"\xff", "blank": b" \r\n"}[problem])


def _break_pair(problem, inputs):
    first, second, limits = inputs
    for file in (first, second) if problem == "combined" else (second,):
        document = json.loads(file.read_text(encoding="utf-8"))
        if problem == "partial":
            document["partial"] = True
        else:
            document["root"].update(virtual=True, name="")
        file.write_text(json.dumps(document), encoding="utf-8")
    if problem == "mixed":
        return None, tr("saved_scope")
    if problem == "partial":
        return second, tr("saved_incomplete")
    return limits, tr("saved_limit_scope", line=2)


@pytest.mark.parametrize("method", ["button", "escape", "escape-before-shortcut", "close"])
def test_large_pair_is_cancellable_and_waits_for_join_with_responsive_window(
        startup, inputs, qapp, monkeypatch, method):
    from PySide6.QtTest import QTest
    active = threading.Event()
    stopped = threading.Event()
    released = threading.Event()
    finished = threading.Event()
    ticks = []
    pressed = []
    messages = []
    worker_ids = []

    def pause(*_args, cancel, **_options):
        worker_ids.append(threading.get_ident())
        active.set()
        if cancel.wait(3):
            stopped.set()
            released.wait(3)
        finished.set()
        raise OSError("closing")

    def tick():
        ticks.append(len(ticks))
        if stopped.is_set():
            released.set()
        if not active.is_set() or pressed:
            return
        for widget in qapp.topLevelWidgets():
            if not isinstance(widget, QProgressDialog) or not widget.isVisible():
                continue
            pressed.append(True)
            if method == "button":
                widget.findChild(QPushButton).click()
            elif method == "close":
                widget.close()
            else:
                if method == "escape-before-shortcut":
                    for shortcut in widget.findChildren(QShortcut):
                        shortcut.setEnabled(False)
                QTest.keyClick(widget, Qt.Key.Key_Escape)
            break

    monkeypatch.setattr(direct, "import_scan", pause)
    monkeypatch.setattr(app.QMessageBox, "exec", lambda box: messages.append(box.text()))
    monkeypatch.setattr(SavedChangesDialog, "exec", lambda _dialog: pytest.fail("stopped pair displayed"))
    pulse = QTimer()
    pulse.timeout.connect(tick)
    pulse.start(15)
    try:
        result = app.main(_argv(*inputs))
    finally:
        pulse.stop()
    assert len(ticks) > 2 and pressed == [True] and not messages
    assert len(worker_ids) == 1 and worker_ids[0] != threading.get_ident()
    assert result == 130 and released.is_set() and finished.is_set()
    assert not any(w.isVisible() for w in qapp.topLevelWidgets() if isinstance(w, QProgressDialog))


@pytest.mark.parametrize("position", [0, 1])
def test_both_snapshots_are_selected_before_either_is_parsed(inputs, tmp_path, monkeypatch, position):
    replacement = _save(tmp_path / "new.json", {"swapped": 9999})
    parse = direct.import_scan
    visited = []

    def change_later(file, **options):
        if not visited:
            replacement.replace(inputs[position])
        visited.append(file)
        return parse(file, **options)

    monkeypatch.setattr(direct, "import_scan", change_later)
    reader = direct._PairReader(direct.startup_changes(_argv(*inputs)))
    reader.run()
    assert reader.scans is None and "replaced" in reader.reason
    assert reader.path == str(inputs[position])
    assert len(visited) == position + 1


def test_repeated_input_preserves_direction_with_unambiguous_labels(inputs):
    first, _second, limits = inputs
    reader = direct._PairReader(direct.startup_changes(_argv(first, first, limits)))
    reader.run()
    assert [scan.label for scan in reader.scans] == [first.stem, first.stem + " (2)"]
    assert [check.change for check in reader.limits.result.checks] == [0, 0, 0, None]


def test_limit_document_remains_the_selected_one_when_path_is_replaced(inputs, tmp_path, monkeypatch):
    limits = inputs[-1]
    replacement = tmp_path / "different.txt"
    replacement.write_text("1000", encoding="utf-8")
    parse = direct.import_scan
    former = limits.parent / "renamed.txt"

    def swap(file, **options):
        if not former.exists():
            limits.replace(former)
            replacement.replace(limits)
        return parse(file, **options)

    monkeypatch.setattr(direct, "import_scan", swap)
    reader = direct._PairReader(direct.startup_changes(_argv(*inputs)))
    reader.run()
    assert reader.scans and reader.limits
    assert reader.limits.text == former.read_text(encoding="utf-8-sig")
    for target in (limits, former):
        with pytest.raises(export.ReportTargetError):
            checked_report(str(target), (reader.limits.source,))
