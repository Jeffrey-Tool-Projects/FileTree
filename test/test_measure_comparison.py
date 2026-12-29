"""The comparison measurements check both limited and complete reports."""

import json
import subprocess
import sys

import pytest

from je_file_tree.core.scan_overview import DEFAULT_ROWS
from tools import measure_comparison
from tools.measure_comparison import measure_overview


@pytest.mark.parametrize(("threshold", "count"), [(0, 7), (30_000, 2), (100_000, 0)])
@pytest.mark.parametrize("flags", [[], ["--csv"]])
def test_comparison_measurement_checks_the_whole_count_and_the_limited_result(threshold, count, flags):
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "tools.measure_comparison", *flags, "--folders", "6", "--limit", "1",
         "--min-change", str(threshold)], capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["count"] == count and report["listed"] == min(count, 1)
    assert report["peak_bytes"] > 0
    if flags:
        assert report["output_bytes"] > 0


def test_preloaded_measurement_needs_no_input_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(tmp_path / "missing"))
    report = measure_comparison.measure(6, limit=1, min_change=30_000)
    assert report["count"] == 2
    assert report["listed"] == 1
    assert not any(tmp_path.iterdir())


def test_csv_measurement_rejects_a_missing_row_beyond_the_preview(monkeypatch):
    collect = measure_comparison.collect_changes

    def truncate(*args, csv, **kwargs):
        report = collect(*args, csv=csv, **kwargs)
        csv.write_bytes(b"".join(csv.read_bytes().splitlines(keepends=True)[:-1]))
        return report

    monkeypatch.setattr(measure_comparison, "collect_changes", truncate)
    with pytest.raises(RuntimeError, match="CSV disagrees"):
        measure_comparison.measure_csv(6, limit=1, min_change=0)


def test_overview_measurement_includes_the_root_and_checks_each_size():
    report = measure_overview(12, limit=4)
    assert report["count"] == 13 and report["listed"] == 4
    assert report["peak_bytes"] > 0


def test_overview_measurement_uses_the_window_limit():
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "tools.measure_comparison", "--overview", "--folders", "6"],
        capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["limit"] == DEFAULT_ROWS
    assert report["listed"] == report["count"] == 7


def test_import_measurement_checks_both_reads_of_the_generated_export():
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "tools.measure_comparison", "--load", "--folders", "12"],
        capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["count"] == 13
    assert report["input_bytes"] > 0 and report["peak_bytes"] > 0
    assert report["cpu_ns"] >= 0
