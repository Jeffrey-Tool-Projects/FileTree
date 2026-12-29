"""Selected comparison inputs survive moving into an export location during a scan or write."""

import json
import os
import threading

import pytest

from je_file_tree import cli
from je_file_tree.core import export
from je_file_tree.core.analysis import summarise
from je_file_tree.core.report import ReportCancelledError, prepare_report, write_html
from je_file_tree.core.scanner import scan
from je_file_tree.report_files import console_labels, write_xlsx


@pytest.fixture
def previous(sample_tree, tmp_path):
    source = tmp_path / "previous.json"
    export.export_json(scan(sample_tree).root, source)
    return source


@pytest.mark.parametrize("move", ["target", "alias", "elsewhere"])
def test_check_all_reports_after_the_scan_before_printing_or_saving(
        sample_tree, previous, tmp_path, monkeypatch, capsys, move):
    first = tmp_path / "first.csv"
    first.write_bytes(b"prior report")
    target = tmp_path / "last.json"
    original = previous.read_bytes()
    run = cli._run_scan

    def relocate(*args):
        result = run(*args)
        if move == "alias":
            target.hardlink_to(previous)
        else:
            previous.rename(target if move == "target" else tmp_path / "away.json")
        return result

    monkeypatch.setattr(cli, "_run_scan", relocate)
    code = cli.main(["scan", str(sample_tree), "--compare", str(previous),
                     "--folders", str(first), "--json", str(target)])
    captured = capsys.readouterr()
    if move == "elsewhere":
        assert code == cli.OK and not captured.err and target.is_file()
        assert first.read_bytes() != b"prior report" and (tmp_path / "away.json").read_bytes() == original
        return
    assert first.read_bytes() == b"prior report" and target.read_bytes() == original
    assert move != "alias" or target.samefile(previous)
    assert code == cli.IO_ERROR and not captured.out and json.loads(captured.err)["kind"] == "error"


@pytest.mark.parametrize("stage", ["import", "csv"])
def test_two_saved_scans_recheck_the_input_before_comparison_and_replacement(
        previous, tmp_path, sample_tree, monkeypatch, capsys, stage):
    after = tmp_path / "after.json"
    (sample_tree / "extra").write_bytes(b"new")
    export.export_json(scan(sample_tree).root, after)
    target = tmp_path / "changes.csv"
    source = previous if stage == "import" else after
    original = source.read_bytes()
    read = cli.import_scan
    format_cell = export.spreadsheet_text
    formatted = []

    def read_scan(path, **kwargs):
        loaded = read(path, **kwargs)
        if stage == "import" and path == str(after):
            source.rename(target)
        return loaded

    def write_cell(text):
        if stage == "csv" and not formatted:
            source.rename(target)
        formatted.append(text)
        return format_cell(text)

    monkeypatch.setattr(cli, "import_scan", read_scan)
    monkeypatch.setattr(export, "spreadsheet_text", write_cell)
    code = cli.main(["compare", str(previous), str(after), "--csv", str(target)])
    assert bool(formatted) == (stage == "csv")
    assert target.read_bytes() == original and not list(tmp_path.glob(".file-tree-*.tmp"))
    captured = capsys.readouterr()
    assert code == cli.IO_ERROR and not captured.out and json.loads(captured.err)["kind"] == "error"


def test_report_conflicts_are_distinct_value_errors_at_selection_and_publication(previous, tmp_path):
    source = export.ReportInput(os.path.realpath(previous), previous.stat())
    with pytest.raises(export.ReportTargetError, match="different file") as conflict:
        export.ReportTarget.checked(previous, [source])
    assert isinstance(conflict.value, ValueError)

    path = tmp_path / "report.csv"
    target = export.ReportTarget.checked(path, [source], message="Choose another name")
    previous.rename(path)
    with pytest.raises(export.ReportTargetError, match="^Choose another name$") as localized:
        export.check_publication(target)
    assert isinstance(localized.value.__cause__, ValueError)


@pytest.mark.parametrize("failure", [OSError, InterruptedError])
def test_report_checks_preserve_io_errors_unless_localized(tmp_path, monkeypatch, failure):
    path = tmp_path / "report.csv"
    target = export.ReportTarget.checked(path, ())
    error = failure("disk unavailable")

    def fail(*args):
        raise error

    monkeypatch.setattr(export, "check_report_target", fail)
    with pytest.raises(failure) as original:
        export.check_publication(target)
    assert original.value is error
    with pytest.raises(export.ReportTargetError, match="^Cannot check destination$") as localized:
        export.ReportTarget.checked(path, (), message="Cannot check destination")
    assert localized.value.__cause__ is error


def test_report_target_keeps_its_original_inputs_when_the_selection_changes(previous, tmp_path):
    path = tmp_path / "tree.png"
    sources = [export.ReportInput(os.path.realpath(previous), previous.stat())]
    original = previous.read_bytes()
    target = export.ReportTarget.checked(path, sources)
    sources.clear()
    previous.rename(path)
    assert os.fspath(target) == str(path)
    with pytest.raises(ValueError, match="different file"):
        export.write_bytes(target, b"image")
    assert path.read_bytes() == original and not list(tmp_path.glob(".file-tree-*.tmp"))


def test_cancelled_binary_report_never_starts_writing(tmp_path, monkeypatch):
    cancel = threading.Event()
    cancel.set()
    monkeypatch.setattr(export.tempfile, "mkstemp", lambda **_: pytest.fail("created a temporary file"))
    with pytest.raises(InterruptedError):
        export.write_bytes(tmp_path / "chart.png", b"image", cancel=cancel)


@pytest.mark.parametrize("kind", ["csv", "html", "xlsx"])
def test_stop_during_publication_check_keeps_previous_report(previous, sample_tree, tmp_path, monkeypatch, kind):
    path = tmp_path / f"report.{kind}"
    path.write_bytes(b"previous")
    cancel = threading.Event()
    source = export.ReportInput(os.path.realpath(previous), previous.stat())
    target = export.ReportTarget.checked(str(path), [source])
    check = export.check_report_target

    def stop(*args):
        check(*args)
        cancel.set()

    monkeypatch.setattr(export, "check_report_target", stop)
    if kind == "csv":
        with pytest.raises(InterruptedError):
            export.export_changes_csv([], target, cancel=cancel)
    else:
        root = scan(sample_tree).root
        report = prepare_report(root, summarise(root), console_labels("en"))
        with pytest.raises(ReportCancelledError):
            if kind == "html":
                write_html(report, [], target, cancel=cancel)
            else:
                write_xlsx(report, target, cancel=cancel)
    assert cancel.is_set() and path.read_bytes() == b"previous"
    assert not list(tmp_path.glob(".file-tree-*.tmp"))
