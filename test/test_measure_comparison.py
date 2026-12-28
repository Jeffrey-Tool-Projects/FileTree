"""The offline ranking measurement checks both limited and empty reports."""

import json
import subprocess
import sys

import pytest


@pytest.mark.parametrize(("threshold", "count"), [(0, 7), (30_000, 2), (100_000, 0)])
def test_comparison_measurement_checks_the_whole_count_and_the_limited_result(threshold, count):
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "tools.measure_comparison", "--folders", "6", "--limit", "1",
         "--min-change", str(threshold)], capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["count"] == count and report["listed"] == min(count, 1)
    assert report["peak_bytes"] > 0
