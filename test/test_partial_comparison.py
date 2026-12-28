"""A folder omitted from a scan does not mean a folder was removed."""

import csv
import json

import pytest
from PySide6.QtWidgets import QFileDialog

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit pytest fixture re-export
from je_file_tree import cli
from je_file_tree.core.compare import SavedScanError, compare, load_saved
from je_file_tree.core.export import export_json
from je_file_tree.core.history import ScanHistory, load_history
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.scan_overview import import_scan, overview
from je_file_tree.core.scanner import ScanCancelledError, ScanOptions, scan
from je_file_tree.gui import i18n
from je_file_tree.gui.scan_overview import ScanOverviewDialog
from je_file_tree.gui.scan_worker import analyse


@pytest.mark.parametrize("earlier", [True, False])
def test_partial_comparison_keeps_changes_in_readable_siblings(tmp_path, earlier, capsys):
    source, old = tmp_path / "data", tmp_path / "old.json"
    (source / "work" / "drafts").mkdir(parents=True)
    (source / "work" / "drafts" / "inner").mkdir()
    (source / "work" / "drafts" / "inner" / "lost.txt").write_bytes(b"not lost")
    (source / "photos").mkdir()
    picture = source / "photos" / "pic.jpg"
    picture.write_bytes(b"old")
    excluded = ScanOptions(exclude=("drafts",))
    export_json(scan(source, options=excluded if earlier else ScanOptions()).root, old)
    picture.write_bytes(b"new content")
    current = scan(source, options=ScanOptions() if earlier else excluded)
    changes = compare(current.root, load_saved(old))
    assert [(row.path, row.change) for row in changes] == [("photos", 8)]
    args = [] if earlier else ["--exclude", "drafts"]
    assert cli.main(["scan", str(source), "--compare", str(old), *args]) == cli.INCOMPLETE
    summary, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["partial"] is not earlier
    assert report["partial"] and [row["path"] for row in report["changes"]] == ["photos"]


def test_a_shallow_comparison_never_reports_partial_totals(tmp_path, sample_tree):
    old = tmp_path / "before.json"
    export_json(scan(sample_tree).root, old, 0)
    current = scan(sample_tree, options=ScanOptions(exclude=("code",)))
    assert compare(current.root, load_saved(old)) == []


def test_known_sibling_addition_and_removal_survive_an_unreadable_branch(tmp_path, sample_tree):
    store = ScanHistory(tmp_path / "history")
    partial = scan(sample_tree, options=ScanOptions(exclude=("code",)))
    saved = load_history(store.save(partial.root))
    (sample_tree / "code-review").mkdir()
    new = scan(sample_tree).root
    assert [(c.path, c.before, c.after) for c in compare(new, saved)] == [("code-review", None, 0)]
    target = tmp_path / "new.json"
    export_json(new, target)
    assert [(c.path, c.before, c.after) for c in compare(partial.root, load_saved(target))] == [
        ("code-review", 0, None)]


def test_an_error_above_a_readable_parent_does_not_hide_known_changes(tmp_path, sample_tree):
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    (sample_tree / ".hidden").mkdir()
    partial = scan(sample_tree, options=ScanOptions(include_hidden=False))
    export_json(partial.root, first)
    (sample_tree / "photos" / "recent").mkdir()
    (sample_tree / "photos" / "recent" / "new").write_bytes(b"new")
    full = scan(sample_tree)
    export_json(full.root, second)
    expected = {"photos", "photos/recent"}
    assert {c.path for c in compare(full.root, load_saved(first))} == expected
    assert {c.path for c in compare(partial.root, load_saved(second))} == expected
    result = overview([import_scan(first), import_scan(second)])
    spread = {row.path: row.spread for row in result.rows}
    assert spread["photos/recent"] == 3 and spread[".hidden"] is None


def test_mixed_comparison_refuses_before_writing_reports(sample_tree, tmp_path, capsys):
    old, report = tmp_path / "combined.json", tmp_path / "report.csv"
    other = tmp_path / "other"
    other.mkdir()
    export_json(scan_roots([sample_tree, other]).root, old)
    with pytest.raises(SavedScanError, match="combined"):
        compare(scan(sample_tree).root, load_saved(old))
    assert cli.main(["scan", str(sample_tree), "--compare", str(old), "--folders", str(report)]) == cli.IO_ERROR
    captured = capsys.readouterr()
    assert not captured.out and "combined" in json.loads(captured.err)["reason"]
    assert not report.exists()


def test_computers_keep_unknown_sizes_and_spreads_blank(qapp, sample_tree, tmp_path, monkeypatch):
    full, short = tmp_path / "full.json", tmp_path / "partial.json"
    export_json(scan(sample_tree).root, full)
    export_json(scan(sample_tree, options=ScanOptions(exclude=("code",))).root, short)
    result = overview([import_scan(full), import_scan(short)])
    rows = {row.path: (row.sizes, row.spread) for row in result.rows}
    assert rows == {"": ((1000, None), None), "code": ((150, None), None),
                    "code/empty": ((0, None), None), "photos": ((250, 250), 0)}
    dialog = ScanOverviewDialog("B")
    try:
        dialog.add_files([str(full), str(short)])
        _wait(qapp, lambda: dialog._current is None)
        assert i18n.tr("compare_incomplete") in dialog.status.text()
        model = dialog.table.model()
        code = next(i for i in range(model.rowCount()) if model.index(i, 0).data() == "code")
        assert [model.index(code, i).data() for i in (2, 3)] == [i18n.tr("size_unknown")] * 2
        for kind in ("csv", "html"):
            target = tmp_path / f"comparison.{kind}"
            monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, path=target: (str(path), ""))
            dialog._export(kind)
            _wait(qapp, lambda: dialog._current is None)
        with (tmp_path / "comparison.csv").open(encoding="utf-8-sig", newline="") as stream:
            table = list(csv.reader(stream))
        assert ["code", "150", "", ""] in table
        assert ["photos", "250", "250", "0"] in table
        html = (tmp_path / "comparison.html").read_text(encoding="utf-8")
        assert i18n.tr("history_incomplete") in html and i18n.tr("size_unknown") in html
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_stop_during_totalling_does_not_report_a_loss_with_no_known_coverage_gaps(
        sample_tree, tmp_path, capsys, monkeypatch):
    baseline, target = tmp_path / "baseline.json", tmp_path / "stopped.json"
    export_json(scan(sample_tree).root, baseline)
    empty = tmp_path / "empty"
    empty.mkdir()
    stopped = scan(empty)

    def interrupted(*_args, **_kwargs):
        raise ScanCancelledError(stopped)

    monkeypatch.setattr(cli, "scan", interrupted)
    assert cli.main(["scan", str(empty), "--compare", str(baseline), "--json", str(target)]) == cli.INTERRUPTED
    summary, report = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["interrupted"] and report["partial"]
    assert report["changes"] == [] and report["count"] == report["listed"] == 0
    assert load_saved(target).partial


def test_window_exports_the_interruption_even_without_a_folder_error(window, tmp_path, sample_tree, qapp, monkeypatch):
    target = tmp_path / "stopped.json"
    baseline = tmp_path / "baseline.json"
    export_json(scan(sample_tree).root, baseline)
    (sample_tree / "photos" / "more.jpg").write_bytes(b"new")
    window.results.show_outcome(analyse(scan(sample_tree), partial=True))
    panel = window.results.changes
    panel.open(str(baseline))
    _wait(qapp, lambda: not panel.busy)
    assert "Total change unknown" in panel.summary.text()
    assert not panel.changes
    window.results.show_dashboard.trigger()
    assert window.results.dashboard.growth.text() == i18n.tr("history_incomplete")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(target), ""))
    window.export_results("json")
    _wait(qapp, target.exists)
    assert load_saved(target).partial


@pytest.mark.parametrize("stamp", ["0001-01-01T00:00:00", "1960-01-01T01:00:00+00:00", "not a time"])
def test_out_of_range_saved_time_uses_the_unknown_label(stamp):
    from je_file_tree.gui.changes_panel import saved_time

    assert saved_time(stamp) == i18n.tr("changes_unknown_time")


@pytest.mark.parametrize("interrupted", [False, True])
def test_gui_explains_unknown_totals_and_clears_the_warning_after_refresh(
        window, qapp, tmp_path, sample_tree, interrupted):
    old = tmp_path / "before.json"
    export_json(scan(sample_tree).root, old)
    (sample_tree / "photos" / "new.jpg").write_bytes(b"more")
    current = scan(sample_tree, options=ScanOptions(exclude=("code",)))
    window.results.show_outcome(analyse(current, partial=interrupted))
    panel = window.results.changes
    panel.open(str(old))
    _wait(qapp, lambda: not panel.busy)
    assert [row.path for row in panel.changes] == ["photos"]
    assert "Total change unknown" in panel.summary.text()
    assert "1,000 B" not in panel.summary.text()
    panel.set_root(scan(sample_tree).root)
    _wait(qapp, lambda: not panel.busy)
    assert "Total change unknown" not in panel.summary.text()
    assert {row.path for row in panel.changes} == {"", "photos"}
