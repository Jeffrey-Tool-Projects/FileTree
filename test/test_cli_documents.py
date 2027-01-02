"""Console reports are the window's: the same tables and texts, written without Qt; disks and leftovers only read."""

import json
import subprocess  # nosec B404 - the interpreter running a fixed check
import sys
import threading

from openpyxl import load_workbook
import pytest

from je_file_tree import cli, cli_reports
from je_file_tree.core.disks import DiskSurvey, Partition, PhysicalDisk
from je_file_tree.core.leftovers import Leftover, Leftovers
from je_file_tree.core.programs import Programs
from je_file_tree.core.report import prepare_report
from je_file_tree.core.analysis import Summary
from je_file_tree.core.scanner import scan
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.report_files import console_labels


def _run(capsys, *args):
    code = cli.main([str(arg) for arg in args])
    captured = capsys.readouterr()
    return code, [json.loads(line) for line in captured.out.splitlines()], captured.err


def _comparable(tables):
    """The tables without the moment the report was made."""
    texts = console_labels("ja")
    moments = {texts["created"], texts["reference"]}
    return [(table.title, table.header, tuple(row for row in table.rows if row[0] not in moments), table.count)
            for table in tables]


def test_the_console_writes_the_windows_tables(sample_tree, tmp_path, capsys, monkeypatch):
    written = []
    monkeypatch.setattr(cli, "write_html", lambda report, charts, target: written.append((report, charts, target)))
    assert _run(capsys, "scan", sample_tree, "--html", tmp_path / "r.html", "--language", "ja")[0] == cli.OK
    report, charts, target = written[0]
    outcome = analyse(scan(sample_tree))  # what the window's report dialog is given
    summary = Summary(outcome.largest, outcome.extensions, outcome.ages, outcome.now)
    window = prepare_report(outcome.result.root, summary, console_labels("ja"))
    assert _comparable(report.tables) == _comparable(window.tables)
    assert (report.title, report.note) == (window.title, window.note)
    assert charts[0][1].startswith(b"\x89PNG") and target.endswith("r.html")


def test_three_reports_are_written_without_qt(sample_tree, tmp_path):
    source = ("from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
              "assert not any(name.split('.')[0] == 'PySide6' for name in sys.modules); sys.exit(code)")
    result = subprocess.run([sys.executable, "-c", source, "scan", str(sample_tree),  # noqa: S603
                             "--html", str(tmp_path / "r-%%.html"), "--folder-page", str(tmp_path / "p.html"),
                             "--excel", str(tmp_path / "r.xlsx"), "--language", "zh-TW"],
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    page, folders = ((tmp_path / name).read_text(encoding="utf-8") for name in ("r-%.html", "p.html"))
    assert "<script" not in page and "big.bin" in page and "data:image/png" in page
    assert '"big.bin"' in folders and 'lang="zh-TW"' in folders
    book = load_workbook(tmp_path / "r.xlsx", read_only=True)
    assert len(book.sheetnames) == 6 and "摘要" in book.sheetnames[0]
    book.close()


def test_the_three_reports_need_different_files_and_a_known_language(sample_tree, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "scan", lambda *_args, **_kwargs: pytest.fail("scanned before the arguments were checked"))
    same = tmp_path / "same.html"
    assert _run(capsys, "scan", sample_tree, "--html", same, "--folder-page", same)[0] == cli.INVALID_ARGUMENTS
    with pytest.raises(SystemExit):
        cli.main(["scan", str(sample_tree), "--html", str(same), "--language", "xx"])
    assert list(tmp_path.glob("same*")) == []


def _disk():
    return PhysicalDisk("disk0", "Model", "NVMe", "ssd", 1000, "healthy", "GPT", 40, 3, None, "reported", (
        Partition(1, 0, 900, "Basic", "Data", ("X:\\", "Y:\\"), "NTFS"),))


def test_disks_prints_the_drives_and_scans_nothing(capsys, monkeypatch):
    monkeypatch.setattr(cli, "scan", lambda *_args, **_kwargs: pytest.fail("disks must not scan"))
    monkeypatch.setattr(cli_reports, "physical_disks", lambda **_kwargs: DiskSurvey((_disk(),)))

    def usage(path):
        if path == "Y:\\":
            raise PermissionError(path)
        return type("Usage", (), {"total": 900, "used": 600, "free": 300})()
    monkeypatch.setattr(cli_reports.shutil, "disk_usage", usage)
    code, documents, error = _run(capsys, "disks")
    assert code == cli.OK and error == "" and len(documents) == 1
    disk = documents[0]["disks"][0]
    assert (disk["model"], disk["health"], disk["temperature_celsius"], disk["power_on_hours"]) == (
        "Model", "healthy", 40, None)
    assert disk["partitions"][0]["volumes"] == [
        {"path": "X:\\", "bytes": 900, "used": 600, "free": 300},
        {"path": "Y:\\", "bytes": None, "used": None, "free": None}]


def test_disks_says_why_it_knows_nothing(capsys, monkeypatch):
    monkeypatch.setattr(cli_reports, "physical_disks", lambda **_kwargs: DiskSurvey((), "timeout", "no answer"))
    code, documents, error = _run(capsys, "disks")
    assert code == cli.IO_ERROR and documents == [] and json.loads(error)["reason"] == "timeout no answer"
    monkeypatch.setattr(cli_reports, "physical_disks", lambda **_kwargs: None)
    assert _run(capsys, "disks") == (cli.INTERRUPTED, [], "")


def _programs(root, **found):
    rows = [Leftover(child, "appdata", 5.0, False, holds_saves=True) for child in root.children if child.is_dir]
    return Programs([], 0, 0, Leftovers(rows, len(rows), **found))


def test_leftovers_lists_what_the_window_lists(sample_tree, capsys, monkeypatch):
    monkeypatch.setattr(cli_reports, "installed_programs",
                        lambda root, *, cancel, leftovers: _programs(root, available=leftovers))
    code, documents, _error = _run(capsys, "leftovers", sample_tree, "--limit", "1")
    found = documents[1]
    assert code == cli.OK and found["kind"] == "leftovers" and found["available"]
    assert found["count"] > found["listed"] == len(found["entries"]) == 1
    assert found["entries"][0]["place"] == "appdata" and found["entries"][0]["holds_saves"]


def test_leftovers_without_a_list_of_programs_is_not_a_clean_result(sample_tree, capsys, monkeypatch):
    monkeypatch.setattr(cli_reports, "installed_programs",
                        lambda _root, **_kwargs: Programs([], 0, 0, Leftovers([], 0, False)))
    code, documents, _error = _run(capsys, "leftovers", sample_tree)
    assert code == cli.INCOMPLETE and documents[1]["available"] is False and not documents[1]["complete"]
    monkeypatch.setattr(cli_reports, "installed_programs", lambda _root, **_kwargs: None)
    assert _run(capsys, "leftovers", sample_tree)[0] == cli.INTERRUPTED


def test_the_real_leftover_rules_run_on_a_made_up_folder(sample_tree):
    args = type("Arguments", (), {"limit": 5})()
    document, code = cli_reports.report_leftovers(args, scan(sample_tree).root, None, threading.Event())
    assert document["entries"] == [] and code in (0, 1)  # 1: this computer reports no installed programs


def test_a_console_search_can_look_inside_the_matching_files(tmp_path, capsys):
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "a.txt").write_bytes(b"a Needle")
    (folder / "b.txt").write_bytes(b"other")
    (folder / "c.bin").write_bytes(b"\0needle")
    code, documents, _error = _run(capsys, "search", folder, "--name", "*", "--contains", "needle")
    found = documents[1]
    assert code == cli.OK and [entry["path"] for entry in found["matches"]] == [str(folder / "a.txt")]
    assert found["count"] == 1 and found["contents"] == {
        "read": 2, "not_text": 1, "online_only": 0, "unreadable": 0, "only_beginning_read": 0}
