"""Measure peak Python allocations during import or while comparing two preloaded scans."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stdout
import gc
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from time import process_time_ns
import tracemalloc

from je_file_tree import cli
from je_file_tree.core.change_report import ChangeFilter, collect_changes
from je_file_tree.core.compare import SavedFolder, SavedScan, child_key, iter_saved_changes
from je_file_tree.core.export import export_json
from je_file_tree.core.node import Node
from je_file_tree.core.scan_overview import DEFAULT_ROWS, ImportedScan, import_scan, overview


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


@contextmanager
def _trace() -> Iterator[None]:
    if tracemalloc.is_tracing():
        raise RuntimeError("Run this measurement in a process without an active allocation trace")
    gc.collect()
    tracemalloc.start()
    try:
        yield
    finally:
        tracemalloc.stop()


def _write_sample(source: SavedScan, path: Path) -> None:
    count = len(source.folders) - 1
    root = Node("projects", True, size=source.size, file_count=count, dir_count=count, children=[])
    for folder in source.folders.values():
        if folder.depth:
            root.children.append(Node(folder.path, True, size=folder.size, file_count=1, parent=root))
    root.children.sort(key=lambda node: -node.size)
    export_json(root, path)


def measure_load(folders: int) -> dict[str, int]:
    """Import one real JSON export twice to measure CPU time without tracing, then peak allocations."""
    if folders < 1:
        raise ValueError("Expected a positive folder count")
    source = _scans(folders)["after"].scan
    cancel = threading.Event()
    with TemporaryDirectory(prefix="filetree-measure-") as temp:
        path = Path(temp) / "projects.json"
        _write_sample(source, path)
        size = path.stat().st_size
        gc.collect()
        start = process_time_ns()
        first = import_scan(path, cancel=cancel).scan
        cpu_ns = process_time_ns() - start
        with _trace():
            second = import_scan(path, cancel=cancel).scan
            peak = tracemalloc.get_traced_memory()[1]
    if (first != second or first.partial or len(first.folders) != folders + 1
            or any(first.folders.get(child_key("", name)) != row for name, row in source.folders.items())):
        raise RuntimeError("The imported folders disagree with the exported scan")
    return {"folders": folders, "input_bytes": size, "count": len(first.folders),
            "cpu_ns": cpu_ns, "peak_bytes": peak}


def measure_overview(folders: int, limit: int = DEFAULT_ROWS) -> dict[str, int]:
    """Check the largest folders and both sizes against a full sort after tracing the overview."""
    if folders < 1 or limit < 1:
        raise ValueError("Expected positive folder and row counts")
    scans = tuple(_scans(folders).values())
    with _trace():
        result = overview(scans, limit=limit)
        peak = tracemalloc.get_traced_memory()[1]

    before, after = (item.scan.folders for item in scans)
    expected = [(row.path, (row.size, after[key].size)) for key, row in before.items()]
    expected.sort(key=lambda pair: (-max(pair[1]), pair[0].lower()))
    if (result is None or result.count != len(expected) or any(row.unknown_columns for row in result.rows)
            or [(row.path, row.sizes) for row in result.rows] != expected[:limit]):
        raise RuntimeError("The limited overview disagrees with the complete ranking")
    return {"folders": folders, "limit": limit, "count": result.count,
            "listed": len(result.rows), "peak_bytes": peak}


def _expected_changes(before: SavedScan, after: SavedScan, min_change: int) -> list[tuple[str, int, int, int]]:
    expected = []
    for key, row in after.folders.items():
        previous = before.folders[key].size
        delta = row.size - previous
        if delta and abs(delta) >= min_change:
            expected.append((row.path, previous, row.size, delta))
    expected.sort(key=lambda row: (-abs(row[3]), -row[3], row[0].lower(), row[0]))
    return expected


def measure_csv(folders: int, limit: int, min_change: int) -> dict[str, int]:
    """Trace a cancellable export, then verify its full contents and the limited preview."""
    if folders < 1 or limit < 1 or min_change < 0:
        raise ValueError("Expected positive folder and row counts and a non-negative threshold")
    scans = _scans(folders)
    before, after = scans["before"].scan, scans["after"].scan
    cancel = threading.Event()
    filters = ChangeFilter(min_change=min_change)
    with TemporaryDirectory(prefix="filetree-measure-") as temp:
        path = Path(temp) / "changes.csv"
        with _trace():
            rows = iter_saved_changes(before, after, cancel=cancel)
            result = collect_changes(rows, limit=limit, filters=filters, csv=path, cancel=cancel)
            peak = tracemalloc.get_traced_memory()[1]

        expected = _expected_changes(before, after, min_change)
        actual = [(row.path, row.before, row.after, row.change) for row in result.rows]
        if result.count != len(expected) or actual != expected[:limit]:
            raise RuntimeError("The CSV preview disagrees with the complete ranking")
        # The generated paths need no CSV quoting. Check every byte, including BOM and line endings.
        with path.open("rb") as stream:
            if stream.readline() != b"\xef\xbb\xbfpath,before_bytes,after_bytes,change_bytes\r\n":
                raise RuntimeError("Unexpected CSV header")
            for name, old, new, delta in expected:
                if stream.readline() != f"{name},{old},{new},{delta}\r\n".encode():
                    raise RuntimeError("The CSV disagrees with the complete ranking")
            if stream.read(1):
                raise RuntimeError("Unexpected extra CSV rows")
        size = path.stat().st_size
    return {"folders": folders, "limit": limit, "min_change": min_change, "count": result.count,
            "listed": len(result.rows), "output_bytes": size, "peak_bytes": peak}


def measure(folders: int, limit: int, min_change: int) -> dict[str, int]:
    """Run the CLI report against preloaded scans and check it against a full sort outside the measurement."""
    if folders < 1 or limit < 1 or min_change < 0:
        raise ValueError("Expected positive folder and row counts and a non-negative threshold")
    scans = _scans(folders)
    before, after = scans["before"].scan, scans["after"].scan
    # Use the actual console defaults outside the measured region. Both trees are already in memory.
    args = cli._parser().parse_args(["compare", scans["before"].label, scans["after"].label, "--limit", str(limit),
                                     "--min-change", str(min_change)])
    with _trace():
        output = StringIO()
        with redirect_stdout(output):
            status = cli._comparison_report(args, before, after)
        report = json.loads(output.getvalue())
        peak = tracemalloc.get_traced_memory()[1]

    eligible = _expected_changes(before, after, min_change)
    expected = [(name, delta) for name, _, _, delta in eligible[:limit]]
    actual = [(row["path"], row["change"]) for row in report["changes"]]
    if (status != cli.OK or report["net_change"] != after.size - before.size or report["count"] != len(eligible)
            or report["listed"] != len(expected) or actual != expected):
        raise RuntimeError("The limited report disagrees with the complete ranking")
    return {"folders": folders, "limit": limit, "min_change": min_change, "count": report["count"],
            "listed": report["listed"], "peak_bytes": peak}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folders", type=int, default=100_000)
    parser.add_argument("--limit", type=int, help=f"rows to show (default 20, {DEFAULT_ROWS} for overview)")
    parser.add_argument("--min-change", type=int, help="minimum absolute change in bytes for CLI and CSV")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--load", action="store_true", help="measure importing one saved scan")
    mode.add_argument("--overview", action="store_true", help="measure the Compare computers table")
    mode.add_argument("--csv", action="store_true", help="measure a complete cancellable CSV export and preview")
    options = parser.parse_args()
    if options.min_change is not None and (options.load or options.overview):
        parser.error("--min-change only applies to CLI and CSV comparisons")
    try:
        if options.load:
            if options.limit is not None:
                parser.error("--limit only applies to comparisons")
            result = measure_load(options.folders)
        elif options.overview:
            result = measure_overview(options.folders, DEFAULT_ROWS if options.limit is None else options.limit)
        else:
            runner = measure_csv if options.csv else measure
            result = runner(options.folders, 20 if options.limit is None else options.limit, options.min_change or 0)
        print(json.dumps(result))
    except (RuntimeError, ValueError) as error:
        parser.error(str(error))
