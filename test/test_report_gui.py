"""Independent chart capture and modal report writing leave user navigation untouched."""

import subprocess  # nosec B404 - a fixed import check in a fresh interpreter
import sys
import threading

import pytest
from PySide6.QtCore import Qt

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_project_review import build_workspace as build_workspace  # noqa: PLC0414 - shared project fixture
from je_file_tree.core.inventory_page import prepare_inventory
from je_file_tree.core.report import check_cancel
from je_file_tree.core.scanner import scan
from je_file_tree.gui.charts import BARS, ChartStack
from je_file_tree.gui import main_window as main_module
from je_file_tree.gui import report_dialog as report_module
from je_file_tree.gui.report_dialog import ReportDialog
from je_file_tree.gui.report_export import capture_report_charts, encode_charts
from je_file_tree.gui.scan_worker import analyse


def test_three_owned_chart_images_preserve_navigation(qapp, sample_tree):
    root = scan(sample_tree).root
    source = ChartStack()
    source.set_view_root(next(child for child in root.children if child.name == "photos"))
    source.set_mode(BARS)
    original = source.view_root
    images = capture_report_charts(root, source, "auto", 1_700_000_000)
    encoded = encode_charts(images, threading.Event())
    assert len(encoded) == 3
    assert all(image.width() == 1000 and image.height() == 600 for _, image in images)
    assert all(png.startswith(b"\x89PNG\r\n\x1a\n") for _, png in encoded)
    assert source.mode == BARS and source.view_root is original
    source.close()
    source.deleteLater()


def test_real_html_worker_saves_whole_scan_without_mutating_charts(qapp, window, sample_tree, tmp_path):
    _scanned(window, qapp, sample_tree)
    root = window.results.outcome.result.root
    window.results.charts.set_view_root(next(child for child in root.children if child.name == "photos"))
    source_root = window.results.charts.view_root
    target = tmp_path / "report.html"
    dialog = ReportDialog(window.results.outcome, "html", str(target), "auto", window.results.charts, window)
    try:
        _wait(qapp, lambda: not dialog.worker.isRunning())
        assert dialog.saved and not dialog.stop_button.isEnabled()
        assert dialog.status.textFormat() == Qt.TextFormat.PlainText
        assert window.results.charts.view_root is source_root
        text = target.read_text(encoding="utf-8")
        assert text.count("data:image/png;base64,") == 3
        assert "big.bin" in text and "1000" in text
    finally:
        dialog.reject()
        dialog.deleteLater()


@pytest.mark.parametrize(("kind", "prepare"), [("xlsx", "prepare_report"), ("inventory", "prepare_inventory")])
def test_stop_and_close_join_worker_and_keep_old_output(qapp, tmp_path, sample_tree, monkeypatch, kind, prepare):
    target = tmp_path / "existing"
    target.write_bytes(b"previous")
    entered, release = threading.Event(), threading.Event()
    original = getattr(report_module, prepare)
    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        check_cancel(kwargs["cancel"])
        return original(*args, **kwargs)
    monkeypatch.setattr(report_module, prepare, slow)
    charts = ChartStack()
    dialog = ReportDialog(analyse(scan(sample_tree)), kind, str(target), "auto", charts)
    _wait(qapp, entered.is_set)
    dialog.stop()
    release.set()
    _wait(qapp, lambda: not dialog.worker.isRunning())
    assert not dialog.saved and target.read_bytes() == b"previous"
    dialog.reject()
    assert not dialog.worker.isRunning()
    message = dialog.status.text()
    dialog._finished("late saved reply", True)
    assert not dialog.saved and dialog.status.text() == message
    dialog.deleteLater()
    charts.deleteLater()


def test_main_menu_excel_export_writes_six_sheets(qapp, window, sample_tree, tmp_path, monkeypatch):
    _scanned(window, qapp, sample_tree)
    target = tmp_path / "report.xlsx"
    monkeypatch.setattr(main_module.QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    def execute(dialog):
        _wait(qapp, lambda: not dialog.worker.isRunning())
        assert dialog.saved
        dialog.reject()
        return 0
    monkeypatch.setattr(ReportDialog, "exec", execute)
    assert window._actions["export_report_xlsx"].isEnabled()
    window.export_report("xlsx")
    assert target.exists()
    assert window.settings.value("export_dir") == str(tmp_path)
    assert window._actions["export_report_html"].text()
    assert not window._actions["export_report_html"].isCheckable()


def test_main_menu_saves_the_folder_page(qapp, window, sample_tree, tmp_path, monkeypatch):
    _scanned(window, qapp, sample_tree)
    target, offered = tmp_path / "folders.html", []
    monkeypatch.setattr(main_module.QFileDialog, "getSaveFileName",
                        lambda *args: offered.append(args[2:]) or (str(target), ""))
    def execute(dialog):
        _wait(qapp, lambda: not dialog.worker.isRunning())
        assert dialog.saved
        dialog.reject()
        return 0
    monkeypatch.setattr(ReportDialog, "exec", execute)
    assert window._actions["export_report_page"].isEnabled()
    window._actions["export_report_page"].trigger()
    assert offered == [("folders.html", "HTML reports (*.html)")]
    text = target.read_text(encoding="utf-8")
    assert '"big.bin"' in text and "data:image/png" not in text


def test_inventory_export_applies_current_policy_off_thread_without_charts(
        qapp, window, build_workspace, tmp_path, monkeypatch):
    folder, policy = build_workspace
    action = window._actions["export_report_inventory"]
    assert not action.isEnabled()
    _scanned(window, qapp, folder)
    window._cleanup_policy = policy
    root = window.results.outcome.result.root
    expected = prepare_inventory(root, policy=policy)
    unrestricted = prepare_inventory(root)
    assert expected.projects.review_size < unrestricted.projects.review_size
    target, offered, jobs = tmp_path / "save.html", [], []
    monkeypatch.setattr(main_module.QFileDialog, "getSaveFileName",
                        lambda *args: offered.append(args[2:]) or (str(target), ""))

    def inspect(*args, **kwargs):
        result = prepare_inventory(*args, **kwargs)
        jobs.append((threading.current_thread(), result))
        return result

    def execute(dialog):
        _wait(qapp, lambda: not dialog.worker.isRunning())
        assert dialog.saved and not dialog.worker.job.charts
        assert dialog.status.text() == f"Saved the inventory to {target}"
        dialog.reject()
        return 0

    monkeypatch.setattr(report_module, "prepare_inventory", inspect)
    monkeypatch.setattr(ReportDialog, "exec", execute)
    assert action.isEnabled()
    action.trigger()
    assert offered == [("inventory.html", "HTML reports (*.html)")]
    assert len(jobs) == 1 and jobs[0][0] is not threading.current_thread() and jobs[0][1] == expected
    html = target.read_text(encoding="utf8")
    assert f"{expected.projects.review_size} B" in html and "Project and tool storage" in html
    assert all(word not in html for word in ("node_modules", "package.json", "Cargo.toml", str(folder), "data:image"))
    assert window.settings.value("export_dir") == str(tmp_path)


def test_starting_the_window_does_not_load_the_excel_writer():
    code = "import sys, je_file_tree.gui.app; sys.exit('openpyxl' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0  # noqa: S603 - fixed code
