"""Console scanning and atomic exports without importing Qt; stdout is newline-delimited JSON."""

from __future__ import annotations

import argparse
import dataclasses
from datetime import datetime
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
from collections.abc import Iterable, Sequence
from typing import TextIO

from je_file_tree.cli_reports import REPORTS, check_arguments, size_argument, survey_disks
from je_file_tree.core import export
from je_file_tree.core.analysis import summarise
from je_file_tree.core.capacity import capacity_ledger
from je_file_tree.core.change_report import CHANGE_KINDS, ChangeFilter, collect_changes
from je_file_tree.core.compare import (FolderChange, SavedScan, comparison_depth, iter_changes, iter_saved_changes,
                                       load_saved)
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.report import prepare_report, write_html
from je_file_tree.core.report_page import prepare_tree, write_page
from je_file_tree.core.scan_overview import import_scan, select_import
from je_file_tree.core.scanner import MAX_SCAN_WORKERS, ScanCancelledError, ScanOptions, ScanResult, scan
from je_file_tree.core.multi_scan import MAX_ROOTS, scan_roots
from je_file_tree.core.treemap_png import DEFAULT_SIZE, MAX_SIDE, render_png
from je_file_tree.report_files import LANGUAGES, console_labels, write_xlsx

OK, INCOMPLETE, INVALID_ARGUMENTS, IO_ERROR, INTERRUPTED = 0, 1, 2, 3, 130
_PLACEHOLDER = re.compile(r"%([%dt])")
_REPORT_FILES = ("html", "folder_page", "excel")
_EXPORTS = ("folders", "largest", "json", "treemap", "file_types", "csv", *_REPORT_FILES)


def _positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(value)
    return number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="je-file-tree-cli")
    commands = parser.add_subparsers(dest="command", required=True)
    input_help = "Set FILETREE_SCAN_INPUT_ROOT to an absolute directory to limit saved scan inputs."
    scanning = commands.add_parser(
        "scan", help="scan, export and compare",
        description=f"Keep --compare and all outputs in separate files.\n{input_help}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="je-file-tree-cli scan data --compare old.json --json today.json --csv changes.csv",
    )
    _add_scan_options(scanning, limit_help="limit --largest and listed changes to N rows each (default %(default)s)")
    scanning.add_argument("--folders", metavar="CSV", help="save folder sizes as CSV")
    scanning.add_argument("--largest", metavar="CSV", help="save the largest files as CSV")
    scanning.add_argument("--json", metavar="FILE", help="save the new folder tree as JSON")
    scanning.add_argument("--compare", metavar="FILE", help="compare this scan with a saved JSON scan")
    _add_export_options(scanning)
    _add_change_options(scanning, live=True)
    offline = commands.add_parser(
        "compare", help="compare two saved JSON scans without scanning again",
        description="Compare two complete JSON scans. Use a separate file for --csv.",
        epilog=input_help,
    )
    offline.add_argument("before", metavar="BEFORE", help="earlier folder tree JSON")
    offline.add_argument("after", metavar="AFTER", help="later folder tree JSON")
    offline.add_argument("--limit", type=_positive, default=1000, metavar="N",
                         help="list up to N changes, largest magnitude first (default 1000)")
    offline.add_argument("--max-depth", type=_depth, metavar="N", help="compare down to level N (0: root only)")
    offline.add_argument("--breakdown", action="store_true",
                         help="count each byte once, including deeper folders in the last visible level")
    _add_change_options(offline)
    for name, (text, add, _report) in REPORTS.items():
        reporting = commands.add_parser(name, help=text)
        _add_scan_options(reporting)
        add(reporting)
    commands.add_parser("disks", help="list the physical disks, their health and their volumes; scans nothing")
    return parser


def _add_change_options(parser: argparse.ArgumentParser, *, live: bool = False) -> None:
    changes = parser.add_argument_group("changes (require --compare)" if live else "changes")
    changes.add_argument("--min-change", type=size_argument, metavar="SIZE",
                         help="list growth or shrinkage of at least SIZE, such as 10M")
    changes.add_argument("--kind", choices=CHANGE_KINDS,
                         help="growth and shrink use the sign of the change. Added and removed include empty folders")
    changes.add_argument("--path-contains", metavar="TEXT",
                         help="match literal text in the recorded relative path, ignoring case (separator /)")
    changes.add_argument("--csv", metavar="FILE", help="save all matching changes, regardless of --limit")


def _depth(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError(value)
    return number


def _image_size(value: str) -> tuple[int, int]:
    width, _, height = value.lower().partition("x")
    try:
        size = int(width), int(height)
    except ValueError as error:
        raise argparse.ArgumentTypeError(value) from error
    if not all(1 <= side <= MAX_SIDE for side in size):
        raise argparse.ArgumentTypeError(value)
    return size


def _add_export_options(parser: argparse.ArgumentParser) -> None:
    """The WizTree-style export options: treemap image, file types, depth and order."""
    parser.add_argument("--treemap", metavar="PNG", help="save the treemap as a PNG image")
    parser.add_argument("--treemap-size", type=_image_size, default=DEFAULT_SIZE, metavar="WxH",
                        help="treemap image size in pixels (default 1920x1080)")
    parser.add_argument("--file-types", metavar="CSV", help="save the space per file extension")
    parser.add_argument("--types-sort", choices=("size", "files", "name"), default="size")
    parser.add_argument("--max-depth", type=_depth, metavar="N",
                        help="folder levels below the scanned folder in --folders and --json (0: only it)")
    parser.add_argument("--sort", choices=tuple(export.SORTS), help="order of the --folders and --largest rows")
    parser.add_argument("--split-names", action="store_true",
                        help="add root, folder, name and extension columns to --folders and --largest")
    parser.add_argument("--html", metavar="HTML", help="save the scan report as a page without any script")
    parser.add_argument("--folder-page", metavar="HTML", help="save an offline page whose folders open with a click")
    parser.add_argument("--excel", metavar="XLSX", help="save the scan report as an Excel workbook")
    parser.add_argument("--language", choices=LANGUAGES, default=LANGUAGES[0],
                        help="language of --html, --folder-page and --excel (default en)")


def _add_scan_options(parser: argparse.ArgumentParser, *, limit_help: str | None = None) -> None:
    parser.add_argument("root")
    parser.add_argument("--also", action="append", default=[], metavar="ROOT")
    parser.add_argument("--workers", type=_positive, default=2, help=f"scan threads (1-{MAX_SCAN_WORKERS})")
    parser.add_argument("--limit", type=_positive, default=1000, metavar="N" if limit_help else None, help=limit_help)
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--no-hidden", action="store_true")
    parser.add_argument("--gentle", action="store_true")
    parser.add_argument("--count-hard-links", action="store_true")


def expand_name(target: str, when: datetime) -> str:
    """An export filename with ``%d`` as the date (YYYYMMDD), ``%t`` as the time (HHMMSS) and ``%%`` as ``%``.

    The same placeholders as WizTree's ``/export``, so a scheduled export can keep one file per run.
    Any other ``%`` sequence stays as typed.
    """
    parts = {"%": "%", "d": when.strftime("%Y%m%d"), "t": when.strftime("%H%M%S")}
    return _PLACEHOLDER.sub(lambda match: parts[match[1]], target)


def _expand_exports(args: argparse.Namespace, when: datetime) -> None:
    for name in _EXPORTS:
        if getattr(args, name, None):
            setattr(args, name, expand_name(getattr(args, name), when))


def _check_comparison_target(target: str, sources: Iterable[export.ReportInput], options: str) -> None:
    try:
        export.check_report_target(target, sources)
    except ValueError as error:
        raise ValueError(f"{error} ({options})") from error


def _check_exports(args: argparse.Namespace, loaded: export.ReportInput | None = None) -> None:
    targets = {name: path for name in _EXPORTS if (path := getattr(args, name)) is not None}
    options = {f"--{name.replace('_', '-')}": path for name, path in targets.items()}
    destinations: dict[str, list[str]] = {}
    for option, target in options.items():
        try:
            destination = export.export_destination(target)
        except ValueError as error:
            raise ValueError(f"{error} ({option})") from error
        destinations.setdefault(destination, []).append(option)
    for flags in destinations.values():
        if len(flags) > 1:
            raise ValueError(f"each export needs a different filename ({', '.join(flags)})")
    if loaded is not None:
        for name, target in targets.items():
            setattr(args, name, export.ReportTarget.checked(target, (loaded,)))
    elif args.compare and targets:
        source = export.ReportInput(os.path.realpath(args.compare))
        for option, target in options.items():
            _check_comparison_target(target, (source,), f"{option} with --compare")


def _comparison_csv(target: str, before: str, after: str) -> str:
    target = expand_name(target, datetime.now())  # noqa: DTZ005 - use local time for export names
    sources = (export.ReportInput(os.path.realpath(path)) for path in (before, after))
    _check_comparison_target(target, sources, "--csv")
    return target


def _usable(args: argparse.Namespace) -> bool:
    """Whether a report's conditions can be used; says why not on stderr."""
    try:
        if args.command == "compare":
            if args.csv is not None:
                args.csv = _comparison_csv(args.csv, args.before, args.after)
            return True
        if not args.root or not all(args.also) or len(args.also) >= MAX_ROOTS:
            raise ValueError(f"expected 1 to {MAX_ROOTS} nonempty scan roots")
        if args.workers > MAX_SCAN_WORKERS:
            raise ValueError(f"--workers cannot exceed {MAX_SCAN_WORKERS}")
        if args.command == "scan":
            if args.compare == "":
                raise ValueError("expected a saved scan filename for --compare")
            options = (args.kind, args.min_change, args.path_contains, args.csv)
            if args.compare is None and any(value is not None for value in options):
                raise ValueError("--kind, --min-change, --path-contains and --csv require --compare")
            _expand_exports(args, datetime.now())  # noqa: DTZ005 - local time names the user's files
            _check_exports(args)
        check_arguments(args)
    except ValueError as error:
        _emit(sys.stderr, {"kind": "error", "reason": str(error)})
        return False
    return True


def _report(args: argparse.Namespace, result: ScanResult, coverage: Coverage, cancel: threading.Event) -> int:
    document, code = REPORTS[args.command][2](args, result.root, coverage, cancel)
    if code is None:
        return INTERRUPTED
    _emit(sys.stdout, document | {"complete": coverage.complete})
    return code


def _emit(stream: TextIO, document: dict) -> None:
    # ASCII JSON also works on a Windows console whose encoding cannot represent a scanned name.
    stream.write(json.dumps(document, ensure_ascii=True) + "\n")


def _run_scan(args: argparse.Namespace, cancel: threading.Event) -> tuple[ScanResult, bool]:
    try:
        options = ScanOptions(workers=args.workers, include_hidden=not args.no_hidden,
                              exclude=tuple(args.exclude), gentle=args.gentle, count_hard_links=args.count_hard_links,
                              windows_owners=bool(getattr(args, "owner", "")))
        return (scan_roots([args.root, *args.also], options=options, cancel=cancel) if args.also else
                scan(args.root, options=options, cancel=cancel)), False
    except ScanCancelledError as stopped:
        if stopped.partial is None:
            raise
        return stopped.partial, True


def _write_reports(args: argparse.Namespace, result: ScanResult, interrupted: bool) -> None:
    """The window's reports, from the same tables and texts; the HTML one shows the treemap only."""
    labels = console_labels(args.language)
    # A stopped scan still exports what it has, so these are not tied to the scan's cancellation.
    report = prepare_report(result.root, summarise(result.root), labels, partial=interrupted)
    if args.html:
        write_html(report, [(labels["treemap"], render_png(result.root, *args.treemap_size))], args.html)
    if args.folder_page:
        write_page(report, prepare_tree(result.root), labels, args.folder_page)
    if args.excel:
        write_xlsx(report, args.excel)


def _reports(args: argparse.Namespace, result: ScanResult, saved: SavedScan | None, interrupted: bool,
             coverage: Coverage) -> None:
    if args.folders:
        export.export_folders_csv(result.root, args.folders, args.max_depth, args.sort, split=args.split_names)
    if args.largest or args.file_types:
        summary = summarise(result.root, args.limit)
        if args.largest:
            largest = sorted(summary.largest, key=export.SORTS[args.sort]) if args.sort else summary.largest
            export.export_files_csv(largest, args.largest, split=args.split_names)
        if args.file_types:
            export.export_types_csv(summary.extensions, args.file_types, args.types_sort)
    partial = interrupted or not coverage.complete or bool(coverage.unsafe)
    if args.json:
        export.export_json(result.root, args.json, args.max_depth, partial=partial)
    if args.treemap:
        export.write_bytes(args.treemap, render_png(result.root, *args.treemap_size))
    if any(getattr(args, name) for name in _REPORT_FILES):
        _write_reports(args, result, interrupted)
    if saved is not None:
        rows = iter_changes(result.root, saved, coverage=coverage, interrupted=interrupted)
        report = _changes(args, rows, saved.saved, saved.max_depth)
        _emit(sys.stdout, report | {"partial": partial or saved.partial})


def _changes(args: argparse.Namespace, rows: Iterable[FolderChange], saved: str, depth: int | None) -> dict:
    filters = ChangeFilter(kind=args.kind or "all", min_change=args.min_change or 0,
                           path_contains=args.path_contains or "")
    report = collect_changes(rows, limit=args.limit, filters=filters, csv=args.csv)
    listed = [{"path": row.path, "before": row.before, "after": row.after, "change": row.change}
              for row in report.rows]
    return {"kind": "changes", "saved": saved, "max_depth": depth, "count": report.count,
            "listed": len(listed), "changes": listed}


def _scan_input_root() -> Path | None:
    configured = os.getenv("FILETREE_SCAN_INPUT_ROOT")
    if configured is None:
        return None
    root = Path(configured)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("FILETREE_SCAN_INPUT_ROOT must be an absolute path to an existing directory")
    return root.resolve(strict=True)


def _offline_comparison(args: argparse.Namespace) -> int:
    input_root = _scan_input_root()
    first = select_import(args.before, input_root=input_root)
    second = select_import(args.after, input_root=input_root)
    before = import_scan(args.before, selected=first).scan
    after = import_scan(args.after, selected=second).scan
    return _comparison_report(args, before, after)


def _comparison_report(args: argparse.Namespace, before: SavedScan, after: SavedScan) -> int:
    depth = comparison_depth(before, after, max_depth=args.max_depth)
    rows = iter_saved_changes(before, after, max_depth=depth, breakdown=args.breakdown)
    if args.csv is not None:
        sources = (scan.source for scan in (before, after) if scan.source is not None)
        args.csv = export.ReportTarget.checked(args.csv, sources)
    report = _changes(args, rows, before.saved, depth)
    if args.breakdown:
        report["breakdown"] = True
    _emit(sys.stdout, report | {"format": "file-tree-cli/1", "current": after.saved,
                                "before_root": before.root, "after_root": after.root,
                                "before_bytes": before.size, "after_bytes": after.size,
                                "net_change": after.size - before.size})
    return OK


def _summary(result: ScanResult, coverage: Coverage, interrupted: bool) -> dict:
    ledger = capacity_ledger(result.root, partial=interrupted)
    capacity = {field.name: getattr(ledger, field.name) for field in dataclasses.fields(ledger)
                if field.name != "coverage"}
    return {"format": "file-tree-cli/1", "kind": "scan", "root": result.root.path,
            "roots": ([child.path for child in result.root.children] if result.root.path is None else
                      [result.root.path]),
            "partial": interrupted or not coverage.complete, "interrupted": interrupted,
            "files": result.root.file_count, "folders": result.root.dir_count,
            "logical_bytes": result.root.size, "allocated_estimate_bytes": result.root.allocated,
            "accounted_logical_bytes": result.root.accounted_size,
            "accounted_allocated_estimate_bytes": result.root.accounted_allocated,
            "hard_link_accounting": dataclasses.asdict(result.hard_links) if result.hard_links is not None else None,
            "elapsed_seconds": result.elapsed, "errors": len(result.errors), "capacity": capacity,
            "warnings": result.warnings,
            "coverage": {"known_folders": coverage.known_folders, "skipped_folders": coverage.skipped_folders,
                         "inaccessible_folders": coverage.inaccessible_folders,
                         "pending_folders": coverage.pending_folders, "omitted_bytes": None}}


def _disks(cancel: threading.Event) -> int:
    """Report physical disks or the reason the system gave none."""
    document, problem = survey_disks(cancel)
    if document is None:
        return INTERRUPTED
    if problem:
        _emit(sys.stderr, {"kind": "error", "reason": problem})
        return IO_ERROR
    _emit(sys.stdout, document)
    return OK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the console command; return 0/1/2/3/4/130 for success/partial/arguments/I/O/over budget/interruption.

    Each requested export is atomic independently. Ctrl+C stops the scan and exports its partial
    snapshot; a second Ctrl+C aborts immediately. No move or removal is offered by this entry point.
    Argument parsing uses argparse's standard help/error messages; report keys are a fixed JSON protocol.
    """
    args = _parser().parse_args(argv)
    cancel = threading.Event()

    def interrupt(_number: int, _frame: object) -> None:
        if args.command == "compare" or cancel.is_set():
            raise KeyboardInterrupt
        cancel.set()

    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        if args.command == "disks":
            return _disks(cancel)
        if not _usable(args):
            return INVALID_ARGUMENTS
        if args.command == "compare":
            return _offline_comparison(args)
        saved = load_saved(args.compare, input_root=_scan_input_root()) if getattr(args, "compare", None) else None
        if saved is not None:
            saved.check_scope(combined=bool(args.also))
        result, interrupted = _run_scan(args, cancel)
        coverage = coverage_of(result.root)
        if saved is not None:
            _check_exports(args, saved.source)
        _emit(sys.stdout, _summary(result, coverage, interrupted))
        if result.errors:
            _emit(sys.stderr, {"kind": "scan_errors", "entries": result.errors})
        complete = OK if coverage.complete else INCOMPLETE
        if args.command == "scan":
            _reports(args, result, saved, interrupted, coverage)
            if saved is not None and (saved.partial or coverage.unsafe):
                complete = INCOMPLETE
        elif not interrupted:
            complete = _report(args, result, coverage, cancel) or complete
        return INTERRUPTED if interrupted or cancel.is_set() else complete
    except (KeyboardInterrupt, ScanCancelledError):
        return INTERRUPTED
    except Exception as error:  # noqa: BLE001 - CLI boundary preserves the JSON error protocol
        _emit(sys.stderr, {"kind": "error", "reason": str(error) or type(error).__name__})
        return IO_ERROR
    finally:
        signal.signal(signal.SIGINT, previous)


if __name__ == "__main__":
    raise SystemExit(main())
