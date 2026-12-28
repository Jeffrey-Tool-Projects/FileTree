"""The comparison measurements check both limited and complete reports."""

import json
import subprocess
import sys

import pytest

from je_file_tree.core.scan_overview import DEFAULT_ROWS
from tools.measure_comparison import measure_overview


@pytest.mark.parametrize(("threshold", "count"), [(0, 7), (30_000, 2), (100_000, 0)])
def test_comparison_measurement_checks_the_whole_count_and_the_limited_result(threshold, count):
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "tools.measure_comparison", "--folders", "6", "--limit", "1",
         "--min-change", str(threshold)], capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["count"] == count and report["listed"] == min(count, 1)
    assert report["peak_bytes"] > 0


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
