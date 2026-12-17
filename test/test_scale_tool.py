"""The scale tool limits a real scan and reports incomplete measurements honestly."""

from argparse import Namespace
from pathlib import Path

from tools import measure_scale


def test_scale_measurement_reports_scan_and_bounded_layouts(tmp_path: Path) -> None:
    (tmp_path / "file.txt").write_text("hello", encoding="utf-8")
    args = Namespace(root=str(tmp_path), workers=1, memory_mb=4096, seconds=30,
                     duplicates_seconds=0, gui=False, gentle=False, file_times=False, low_memory=False)
    report = measure_scale.measure(args)
    assert report["entries"] == 2
    assert report["reader"] in {"native", "python", "table"}
    assert report["logical_bytes"] == 5
    assert not report["partial"]
    assert report["json_bytes"] > 0
    assert report["treemap_items"] <= 20000
    assert report["sunburst_items"] <= 5000
    assert report["process_peak_resident"] >= report["scan_process_peak_resident"] > 0


def test_scan_only_skips_analysis_and_distinguishes_peak_from_samples(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(measure_scale, "resident_bytes", lambda: measure_scale.MB)
    monkeypatch.setattr(measure_scale, "process_peak_bytes", lambda: 10 * measure_scale.MB)
    args = Namespace(root=str(tmp_path), workers=1, memory_mb=5, seconds=30,
                     duplicates_seconds=0, gui=False, gentle=False, file_times=False, low_memory=False, scan_only=True)
    report = measure_scale.measure(args)
    assert not report["partial"]
    assert "analysis_seconds" not in report and "json_bytes" not in report
    assert report["sampled_peak_resident"] == measure_scale.MB
    assert report["process_peak_resident"] == report["scan_process_peak_resident"] == 10 * measure_scale.MB


def test_scale_memory_budget_returns_partial_tree(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "file.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setattr(measure_scale, "resident_bytes", lambda: 2 * measure_scale.MB)
    args = Namespace(root=str(tmp_path), workers=1, memory_mb=1, seconds=30,
                     duplicates_seconds=0, gui=False, gentle=False, file_times=False, low_memory=False)
    report = measure_scale.measure(args)
    assert report["partial"]
    assert report["stop_reason"] == "memory budget"
    assert report["scan_process_peak_resident"] > 0
