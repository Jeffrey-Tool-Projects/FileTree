"""The offscreen stress probe must drive the real media page and replacement scans."""

import json
from pathlib import Path
import subprocess
import sys


def test_workspace_cycles_releases_reads_and_scans():
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "tools.measure_workspace_cycles", "--cycles", "2"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout.splitlines()[-1])
    assert report["complete"] and report["cycles"] == 2
    assert report["cancelled"] == report["dialogs"] == 2
    assert report["rss"] > 0 and report["handles"] > 0
    assert report["cancel_p95_ms"] >= 0 and report["join_p95_ms"] >= 0
