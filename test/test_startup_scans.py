"""Standalone comparisons never reinterpret a snapshot, an invalid option or a saved root as a scan."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings

from test_gui import _wait
from test_scan_overview import _save
from je_file_tree.core.formatting import AUTO_UNIT, DECIMAL, size_base
from je_file_tree.core.scan_overview import MAX_SCANS
from je_file_tree.gui import app
from je_file_tree.gui.saved_changes import SavedChangesDialog
from je_file_tree.gui.scan_overview import ScanOverviewDialog, startup_files


def test_startup_preserves_native_names_order_and_repeated_snapshots(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    names = ("work folder/old #1.json", "第一次建置 30%.JSON", "new.json", "new.json")
    expected = tuple(str(tmp_path / name) for name in names)
    assert startup_files(["--portable", "--open-scans", *names]) == expected
    assert startup_files(["--open-scans", *names, "--portable"]) == expected
    assert startup_files(["--open-scans", *expected]) == expected
    assert startup_files(["--open-scans", *(names[:1] * MAX_SCANS)]) == expected[:1] * MAX_SCANS
    assert startup_files(["regular folder.json"]) is None
    assert startup_files(["--background"]) is None
    assert not (tmp_path / "new.json").exists()


@pytest.mark.parametrize("args", [
    ["--open-scans"], ["--open-scans=old.json"], ["folder", "--open-scans", "old.json"],
    ["--open-scans", "old.json", "folder"], ["--open-scans", "a.json", "--open-scans", "b.json"],
    ["--open-scans", "a.json", "--background"], ["--open-scans", "--restore-workspace={}", "one.json"],
    ["--open-scans", "one.json", "https://example.invalid/other.json"],
    ["--open-scans", "file:///home/x.json"], ["--open-scans", "//host/share/x.json"],
    ["--open-scans", r"\\host\share\x.json"], ["--open-scans", "a\0b.json"],
    ["--open-scans", *(["one.json"] * (MAX_SCANS + 1))],
])
def test_invalid_requests_are_rejected_as_a_whole(args):
    assert startup_files(args) == ()


@pytest.fixture
def startup(tmp_path, qapp, monkeypatch):
    settings = QSettings(str(tmp_path / "startup.ini"), QSettings.Format.IniFormat)
    settings.setValue("unit", "MB")
    settings.setValue("decimal_units", True)
    events = []
    diagnostics = SimpleNamespace(end=lambda: events.append("closed"))
    monkeypatch.setattr(app.diagnostics, "begin", lambda: diagnostics)
    monkeypatch.setattr(app, "QSettings", lambda: settings)
    monkeypatch.setattr(app, "_configure_interface", lambda _settings: events.append("configured"))
    monkeypatch.setattr(app, "pace_workers", lambda: events.append("paced"))
    for name in ("wants_admin_prompt", "create_workspace", "folder_at_start", "_open"):
        monkeypatch.setattr(app, name, lambda *_args: pytest.fail("a comparison must never open the workspace"))
    return settings, events


def test_malformed_request_ends_without_work_or_admin_prompt(monkeypatch, startup):
    _settings, events = startup
    monkeypatch.setattr(app.QMessageBox, "warning", lambda _parent, _title, text: events.append(text))
    assert app.main(["--open-scans", "a.json", "--background"]) == 2
    assert len(events) == 3 and events[0] == "configured" and events[-1] == "closed"
    assert "--open-scans" in events[1] and str(MAX_SCANS) in events[1]


def test_standalone_window_opens_a_pair_and_preserves_a_failed_import(qapp, startup, tmp_path, monkeypatch):
    _settings, events = startup
    first = _save(tmp_path / "old.json", {"out": 10})
    second = _save(tmp_path / "new.json", {"out": 25})
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    paths = first, broken, second
    prior = {path: path.read_bytes() for path in paths}
    original = size_base()

    def describe(dialog):
        dialog.show()
        _wait(qapp, lambda: dialog._current is None)
        assert dialog.parentWidget() is None and dialog.unit == "MB" and size_base() == DECIMAL
        assert dialog.changes.isEnabled()
        assert [scan.scan.size for scan in dialog._scans] == [10, 25]
        assert "broken.json" in dialog.status.text()
        dialog.changes.click()
        events.append("overview")
        dialog.reject()
        return 0

    def compare(dialog):
        _wait(qapp, lambda: dialog._current is None)
        assert dialog._request is not None
        values = {row.path: row.change for row in dialog._request.preview.rows}
        assert values == {"": 15, "out": 15}
        events.append("pair")
        dialog.reject()
        return 0

    monkeypatch.setattr(ScanOverviewDialog, "exec", describe)
    monkeypatch.setattr(SavedChangesDialog, "exec", compare)
    assert app.main(["--open-scans", *map(str, paths)]) == 0
    assert events == ["configured", "paced", "pair", "overview", "closed"]
    assert {path: path.read_bytes() for path in paths} == prior and size_base() == original


def test_early_close_cancels_and_joins_the_import(startup, monkeypatch, tmp_path):
    settings, events = startup
    settings.setValue("unit", "other")
    watched = []

    def close(dialog):
        assert dialog.unit == AUTO_UNIT and dialog._current is not None
        watched.append(dialog._current)
        return 0

    monkeypatch.setattr(ScanOverviewDialog, "exec", close)
    assert app.main(["--open-scans", str(tmp_path / "a.json")]) == 0
    assert len(watched) == 1 and watched[0].cancel.is_set() and not watched[0].isRunning()
    assert events[-1] == "closed"


@pytest.mark.parametrize("setting", ["folder", "invalid"])
def test_configured_folder_limits_only_startup_files(qapp, startup, tmp_path, monkeypatch, caplog, setting):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    inside = _save(allowed / "inside.json", {"out": 10})
    outside = _save(tmp_path / "outside.json", {"out": 25})
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(allowed) if setting == "folder" else "relative")
    seen = []

    def describe(dialog):
        dialog.show()
        _wait(qapp, lambda: dialog._current is None)
        seen.append(([scan.scan.size for scan in dialog._scans], dialog.status.text()))
        dialog.add_files([str(outside)])  # chosen in the window: the setting is for command lines
        _wait(qapp, lambda: dialog._current is None)
        seen.append([scan.scan.size for scan in dialog._scans])
        dialog.reject()
        return 0

    monkeypatch.setattr(ScanOverviewDialog, "exec", describe)
    assert app.main(["--open-scans", str(outside), str(inside)]) == 0
    (sizes, status), after = seen
    if setting == "folder":
        assert sizes == [10] and after == [10, 25]
        assert "outside.json" in status and "outside the configured input directory" in status
        assert "inside.json" not in status
    else:
        assert sizes == [] and after == [25]
        assert "FILETREE_SCAN_INPUT_ROOT" in status and "inside.json" in status and "outside.json" in status
    assert not caplog.records, "a refused file is an expected answer, not a program error"
