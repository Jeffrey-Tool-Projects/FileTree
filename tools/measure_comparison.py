"""Measure peak Python allocations for an offline terminal report after both scans have loaded."""

from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import gc
from io import StringIO
import json
import tracemalloc
from unittest.mock import patch

from je_file_tree import cli
from je_file_tree.core.compare import SavedFolder, SavedScan
from je_file_tree.core.scan_overview import ImportedScan


def _scans(count: int) -> dict[str, ImportedScan]:
    old, new = {}, {}
    for i in range(count):
        path = f"project Folder {i:06d}"
        change = (i * 7919) % 100_003 + 1
        old[path] = SavedFolder(path, 200_000, 1)
        new[path] = SavedFolder(path, 200_000 + (-change if i % 2 else change), 1)
    scans = {}
    for label, folders in (("before", old), ("after", new)):
        folders[""] = SavedFolder("", sum(row.size for row in folders.values()))
        scans[label] = ImportedScan(label, SavedScan(label, "", folders))
    return scans


def measure(folders: int, limit: int, min_change: int) -> dict[str, int]:
    """Run the CLI report against preloaded scans and check it against a full sort outside the measurement."""
    if folders < 1 or limit < 1 or min_change < 0:
        raise ValueError("Expected positive folder and row counts and a non-negative threshold")
    if tracemalloc.is_tracing():
        raise RuntimeError("Run this measurement in a process without an active allocation trace")
    scans = _scans(folders)
    args = argparse.Namespace(before="before", after="after", limit=limit, min_change=min_change,
                              max_depth=None, csv=None)
    with patch.object(cli, "import_scan", scans.__getitem__):
        gc.collect()
        tracemalloc.start()
        try:
            output = StringIO()
            with redirect_stdout(output):
                status = cli._offline_comparison(args)
            report = json.loads(output.getvalue())
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    before, after = scans["before"].scan, scans["after"].scan
    deltas = {key: row.size - before.folders[key].size for key, row in after.folders.items()}
    eligible = [key for key, delta in deltas.items() if delta and abs(delta) >= min_change]
    eligible.sort(key=lambda key: (-abs(deltas[key]), -deltas[key], key.lower(), key))
    expected = [(key, deltas[key]) for key in eligible[:limit]]
    actual = [(row["path"], row["change"]) for row in report["changes"]]
    if (status != cli.OK or report["net_change"] != after.size - before.size or report["count"] != len(eligible)
            or report["listed"] != len(expected) or actual != expected):
        raise RuntimeError("The limited report disagrees with the complete ranking")
    return {"folders": folders, "limit": limit, "min_change": min_change, "count": report["count"],
            "listed": report["listed"], "peak_bytes": peak}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folders", type=int, default=100_000)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--min-change", type=int, default=0, help="minimum absolute change in bytes")
    options = parser.parse_args()
    try:
        print(json.dumps(measure(options.folders, options.limit, options.min_change)))
    except (RuntimeError, ValueError) as error:
        parser.error(str(error))
