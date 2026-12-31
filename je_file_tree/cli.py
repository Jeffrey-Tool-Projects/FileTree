"""Console scanning and atomic exports without importing Qt; stdout is newline-delimited JSON."""

from __future__ import annotations

import argparse
import dataclasses
from datetime import datetime
import json
import os
import re
import signal
import sys
import threading
from collections.abc import Iterable, Sequence
from typing import NoReturn, TextIO

from je_file_tree import __version__
from je_file_tree.cli_reports import (
    OVER_BUDGET, REPORTS, check_arguments, project_counts, size_argument, survey_disks, tool_counts,
)
from je_file_tree.core import export
from je_file_tree.core.analysis import summarise
from je_file_tree.core.capacity import capacity_ledger
from je_file_tree.core.change_page import ChangePage, ScanStamp, write_change_page
from je_file_tree.core.change_report import CHANGE_KINDS, ChangeFilter, ChangeReport, collect_changes
from je_file_tree.core.compare import (FolderChange, SavedScan, comparison_depth, folder_key, iter_changes,
                                       iter_saved_changes, load_saved)
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.dev_tools import ToolSummary, dev_tools, summarise_tools
from je_file_tree.core.growth import GrowthCheck, GrowthRule, check_growth, summarize_growth
from je_file_tree.core.growth_input import parse_limits, read_limits
from je_file_tree.core.inventory_csv import write_stores
from je_file_tree.core.inventory_page import InventoryPage, write_inventory_page
from je_file_tree.core.node import Node
from je_file_tree.core.projects import ProjectInventory
from je_file_tree.core.report import ReportCancelledError, prepare_report, write_html
from je_file_tree.core.report_page import prepare_tree, write_page
from je_file_tree.core.scan_overview import configured_input_root, import_scan, select_import
from je_file_tree.core.scanner import MAX_SCAN_WORKERS, ScanCancelledError, ScanOptions, ScanResult, scan
from je_file_tree.core.multi_scan import MAX_ROOTS, scan_roots
from je_file_tree.core.treemap_png import DEFAULT_SIZE, MAX_SIDE, render_png
from je_file_tree.report_files import LANGUAGES, change_labels, console_labels, inventory_labels, write_xlsx

OK, INCOMPLETE, INVALID_ARGUMENTS, IO_ERROR, INTERRUPTED = 0, 1, 2, 3, 130
_PLACEHOLDER = re.compile(r"%([%dt])")
_REPORT_FILES = ("html", "folder_page", "excel")
_EXPORTS = ("folders", "largest", "json", "treemap", "file_types", "csv", "changes_html",
            "shared_html", "shared_changes_html",
            "projects_csv", "project_locations_csv", "locations_csv", "dev_tools_csv", "inventory_html", *_REPORT_FILES)


def _positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(value)
    return number


class _SummaryArgumentError(ValueError):
    """An invalid CI invocation whose command line may contain private input paths."""


class _SummaryParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        """Keep argparse from echoing literal arguments into CI logs."""
        raise _SummaryArgumentError from None


def _parser(*, summary: bool = False) -> argparse.ArgumentParser:
    parser = (_SummaryParser if summary else argparse.ArgumentParser)(prog="je-file-tree-cli")
    parser.add_argument("--version", action="version", version=f"FileTree {__version__}")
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
    scanning.add_argument("--inventories", action="store_true",
                          help="include current project and tool totals from the same scan (requires --ci-summary)")
    _add_export_options(scanning)
    _add_change_options(scanning, live=True)
    offline = commands.add_parser(
        "compare", help="compare two saved JSON scans without scanning again",
        description="Compare two complete JSON scans. Use separate files for --csv and --html.",
        epilog=input_help,
    )
    offline.add_argument("before", metavar="BEFORE", help="earlier folder tree JSON")
    offline.add_argument("after", metavar="AFTER", help="later folder tree JSON")
    offline.add_argument("--limit", type=_positive, default=1000, metavar="N",
                         help="list up to N changes, largest magnitude first (default 1000)")
    offline.add_argument("--max-depth", type=_depth, metavar="N", help="compare down to level N (0: root only)")
    offline.add_argument("--language", choices=LANGUAGES, default=LANGUAGES[0],
                         help="language of the HTML comparison (default en)")
    _add_change_options(offline)
    for name, (text, add, _report) in REPORTS.items():
        reporting = commands.add_parser(name, help=text)
        _add_scan_options(reporting)
        add(reporting)
        if name in ("projects", "dev-tools", "search", "duplicates"):
            _add_summary_option(reporting)
    commands.add_parser("disks", help="list the physical disks, their health and their volumes; scans nothing")
    return parser


def _add_summary_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ci-summary", action="store_true",
                        help="print one JSON summary without paths, listed entries or saved times. "
                             "Errors use fixed messages. File exports keep their requested detail")


def _add_change_options(parser: argparse.ArgumentParser, *, live: bool = False) -> None:
    _add_summary_option(parser)
    changes = parser.add_argument_group("changes (require --compare)" if live else "changes")
    if live:
        changes.add_argument("--change-depth", type=_depth, metavar="N",
                             help="compare down to level N, independently of --max-depth for exports")
    changes.add_argument("--breakdown", action="store_true",
                         help="count each byte once, including deeper folders in the last visible level")
    changes.add_argument("--min-change", type=size_argument, metavar="SIZE",
                         help="list growth or shrinkage of at least SIZE, such as 10M")
    changes.add_argument("--kind", choices=CHANGE_KINDS,
                         help="growth and shrink use the sign of the change. Added and removed include empty folders")
    changes.add_argument("--path-contains", metavar="TEXT",
                         help="match literal text in the recorded relative path, ignoring case (separator /)")
    changes.add_argument("--csv", metavar="FILE", help="save all matching changes, regardless of --limit")
    changes.add_argument("--changes-html" if live else "--html", metavar="HTML",
                         help="save a script-free page with totals, growth limits and the listed changes")
    changes.add_argument("--shared-changes-html" if live else "--shared-html", metavar="HTML",
                         help="save a local comparison page without paths, timestamps or filter text. "
                         "Other files and default console output keep their original details")
    changes.add_argument("--max-growth", metavar="SIZE", action="append", dest="growth", default=[],
                         type=lambda value: GrowthRule("", size_argument(value)),
                         help="exit 4 if total net growth exceeds SIZE, regardless of display filters")
    changes.add_argument("--growth-budget", metavar="FOLDER=SIZE", action="append", dest="growth",
                         type=_growth_argument, help="limit net growth in a relative folder, repeat for more")
    changes.add_argument("--growth-file", metavar="FILE", action="append", default=[],
                         help="read limits after inline options, one SIZE or FOLDER=SIZE per line "
                              "(UTF-8, up to 8 MiB per file). Repeat for additional files")


def _growth_argument(text: str) -> GrowthRule:
    path, separator, size = text.rpartition("=")
    if not separator or not path:
        raise argparse.ArgumentTypeError("expected a relative FOLDER=SIZE")
    try:
        return GrowthRule(path, size_argument(size))
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _read_growth_files(args: argparse.Namespace) -> None:
    if not args.growth_file:
        return
    try:
        input_root = configured_input_root()
    except ValueError as error:
        raise OSError(str(error)) from error
    rules = list(args.growth)
    sources = []
    for file in args.growth_file:
        try:
            text, source = read_limits(file, input_root=input_root)
            extra = parse_limits(text, combined=bool(getattr(args, "also", None)), existing=rules)
            if not extra:
                raise ValueError("expected at least one growth limit")
        except ValueError as error:
            raise ValueError(f"--growth-file {file!r}, {error}") from error
        rules.extend(extra)
        sources.append(source)
    args.growth, args.growth_sources = rules, tuple(sources)


def _check_change_options(args: argparse.Namespace) -> None:
    keys = {folder_key(rule.path) for rule in args.growth}
    if len(keys) != len(args.growth):
        raise ValueError("Each folder may have only one growth limit")
    if args.command == "scan":
        if args.inventories and not args.ci_summary:
            raise ValueError("--inventories requires --ci-summary")
        if args.compare == "":
            raise ValueError("expected a saved scan filename for --compare")
        if args.also and any(keys):
            raise ValueError("--growth-budget requires a single scan root")
        options = (args.kind, args.min_change, args.path_contains, args.csv, args.changes_html,
                   args.shared_changes_html, args.change_depth)
        if args.compare is None and (args.growth or args.growth_file or args.breakdown
                                     or any(value is not None for value in options)):
            raise ValueError("--kind, --min-change, --path-contains, --csv, --changes-html, --change-depth, "
                             "--shared-changes-html, --breakdown, --max-growth, --growth-budget and --growth-file "
                             "require --compare")
    _read_growth_files(args)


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
    parser.add_argument("--projects-csv", metavar="CSV", help="save all projects and their size breakdowns")
    parser.add_argument("--project-locations-csv", metavar="CSV", help="save Git and rebuildable paths once each")
    parser.add_argument("--dev-tools-csv", metavar="CSV", help="save each development tool store separately")
    parser.add_argument("--inventory-html", metavar="HTML",
                        help="save an offline project and tool usage report without paths or project names")
    parser.add_argument("--policy", metavar="FILE",
                        help="use an exported JSON clean-up policy for project review eligibility only")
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
                        help="language of the HTML and Excel reports, including shared comparisons (default en)")


def _add_scan_options(parser: argparse.ArgumentParser, *, limit_help: str | None = None) -> None:
    parser.add_argument("root")
    parser.add_argument("--also", action="append", default=[], metavar="ROOT")
    parser.add_argument("--workers", type=_positive, default=2, help=f"scan threads (1-{MAX_SCAN_WORKERS})")
    parser.add_argument("--limit", type=_positive, default=1000, metavar="N",
                        help=limit_help or "list up to N rows per report or group (default %(default)s)")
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


def _check_exports(args: argparse.Namespace, *loaded: export.ReportInput | None) -> None:
    targets = {name: path for name in _EXPORTS if (path := getattr(args, name, None)) is not None}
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
    limits = getattr(args, "growth_sources", ())
    if limits:
        for option, target in options.items():
            _check_comparison_target(target, limits, f"{option} with --growth-file")
    if scans := tuple(source for source in loaded if source is not None):
        for name, target in targets.items():
            setattr(args, name, export.ReportTarget.checked(target, scans + limits))
    elif args.command == "compare" and targets:
        inputs = tuple(export.ReportInput(os.path.realpath(path)) for path in (args.before, args.after))
        for option, target in options.items():
            _check_comparison_target(target, inputs, option)
    elif getattr(args, "compare", None) and targets:
        source = export.ReportInput(os.path.realpath(args.compare))
        for option, target in options.items():
            _check_comparison_target(target, (source,), f"{option} with --compare")


def _report_exports(args: argparse.Namespace) -> None:
    """Expand report filenames at one instant and protect any policy through publication."""
    if args.csv is None and getattr(args, "locations_csv", None) is None:
        return
    _expand_exports(args, datetime.now())  # noqa: DTZ005 - use local time for report names
    _check_exports(args)
    policy = getattr(args, "policy_source", None)
    sources = (policy,) if policy is not None else ()
    for name in ("csv", "locations_csv"):
        if (target := getattr(args, name, None)) is not None:
            flag = "--" + name.replace("_", "-")
            message = f"Use a regular file for {flag}, separate from --policy" if sources else None
            setattr(args, name, export.ReportTarget.checked(target, sources, message=message))


def _usable(args: argparse.Namespace) -> bool:
    """Whether a report's conditions can be used; says why not on stderr."""
    try:
        if args.command in ("scan", "compare"):
            _check_change_options(args)
            _expand_exports(args, datetime.now())  # noqa: DTZ005 - local time names the user's files
            _check_exports(args)
        if args.command == "compare":
            return True
        if not args.root or not all(args.also) or len(args.also) >= MAX_ROOTS:
            raise ValueError(f"expected 1 to {MAX_ROOTS} nonempty scan roots")
        if args.workers > MAX_SCAN_WORKERS:
            raise ValueError(f"--workers cannot exceed {MAX_SCAN_WORKERS}")
        check_arguments(args)
        if args.command == "scan" and args.policy_source is not None:
            for name in _EXPORTS:
                if (target := getattr(args, name, None)) is not None:
                    option = "--" + name.replace("_", "-")
                    _check_comparison_target(target, (args.policy_source,), f"{option} with --policy")
        if args.command in ("search", "projects", "dev-tools"):
            _report_exports(args)
    except ValueError as error:
        _error(args, error, "invalid_arguments")
        return False
    return True


def _report(args: argparse.Namespace, result: ScanResult, coverage: Coverage, cancel: threading.Event,
            *, interrupted: bool = False) -> int:
    document, code = ({}, None) if interrupted else REPORTS[args.command][2](args, result.root, coverage, cancel)
    stopped = code is None or cancel.is_set()
    # A file can change after a complete scan. Report the later read separately from scan.partial.
    unknown_budget = args.command == "budget" and document.get("unknown")
    complete = not stopped and coverage.complete and code != INCOMPLETE and not unknown_budget
    if getattr(args, "ci_summary", False):
        payload = _ci_scan_summary(result, coverage, stopped)
        payload["kind"] = args.command.replace("-", "_") + "_summary"
        payload.update(_report_totals(args, document, stopped=stopped, complete=complete))
    elif code is not None:
        payload = document | {"complete": complete}
    else:
        return INTERRUPTED
    if args.command == "search" and (args.min_matches is not None or args.max_matches is not None):
        lower, upper = args.min_matches, args.max_matches
        # This is a condition on the final count. A partial read cannot certify the range.
        count = payload["count"]
        passed = None if not complete else (lower is None or lower <= count) and (upper is None or count <= upper)
        payload["match_check"] = {"min": lower, "max": upper, "passed": passed}
        if passed is False:
            code = OVER_BUDGET
    _emit(sys.stdout, payload)
    return INTERRUPTED if code is None else code


def _report_totals(args: argparse.Namespace, document: dict, *, stopped: bool, complete: bool) -> dict:
    """Select only known counters. Omit query text, paths, owner names and per-file evidence."""
    if args.command in ("projects", "dev-tools"):
        result = {key: None if stopped else document[key] for key in ("detected", "count", "totals")}
        if args.command == "projects":
            result["reviewable_only"] = args.reviewable_only
        return result
    keys = ("count", "bytes") if args.command == "search" else ("groups", "copies", "extra_bytes", "unreadable_files")
    result = {key: None if stopped else document[key] for key in keys}
    result["complete"] = complete
    if args.command == "search" and args.contains:
        checks = ("read", "not_text", "online_only", "unreadable", "only_beginning_read")
        result["contents"] = None if stopped else {key: document["contents"][key] for key in checks}
    return result


def _error(args: argparse.Namespace, error: Exception, category: str) -> None:
    reason = category if getattr(args, "ci_summary", False) else str(error) or type(error).__name__
    _emit(sys.stderr, {"kind": "error", "reason": reason})


def _failure_category(args: argparse.Namespace) -> str:
    if args.command in ("projects", "dev-tools"):
        return "inventory_failed"
    if args.command == "compare" or getattr(args, "compare", None):
        return "comparison_failed"
    return "scan_failed"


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


def _write_inventories(args: argparse.Namespace, root: Node, coverage: Coverage, interrupted: bool,
                       cancel: threading.Event | None) -> dict | None:
    """Share each inventory traversal across CSV, CI counts and the offline usage report."""
    summarize = args.inventories and not interrupted
    both = summarize or args.inventory_html is not None
    result = usage = None
    if both or args.projects_csv or args.project_locations_csv:
        source = ProjectInventory(root, policy=args.cleanup_policy, partial=interrupted,
                                  coverage=coverage, review_limit=0)
        result = source.collect(limit=1, csv=args.projects_csv, locations_csv=args.project_locations_csv,
                                cancel=cancel)
        if result is None:
            return None
    if args.dev_tools_csv:
        found = dev_tools(root, coverage=coverage, cancel=cancel)
        if found is None or write_stores(found, args.dev_tools_csv, scan_complete=coverage.complete,
                                         partial=interrupted, cancel=cancel) is None:
            return None
        usage = ToolSummary.from_uses(found)
    elif both:
        usage = summarise_tools(root, coverage=coverage, cancel=cancel)
        if usage is None:
            return None
    if cancel is not None and cancel.is_set():
        return None
    if args.inventory_html is not None:
        page = InventoryPage.from_results(result, usage, coverage, stopped=interrupted)
        write_inventory_page(page, inventory_labels(args.language), args.inventory_html, cancel=cancel)
    if summarize:
        return {"inventories": {"partial": not coverage.complete, "projects": project_counts(result),
                                "dev_tools": tool_counts(usage)}}
    return {"inventories": None} if args.inventories else {}


def _reports(args: argparse.Namespace, result: ScanResult, saved: SavedScan | None, interrupted: bool,
             coverage: Coverage, cancel: threading.Event | None = None) -> int:
    if args.folders:
        export.export_folders_csv(result.root, args.folders, args.max_depth, args.sort, split=args.split_names)
    if args.largest or args.file_types:
        summary = summarise(result.root, args.limit)
        if args.largest:
            largest = sorted(summary.largest, key=export.SORTS[args.sort]) if args.sort else summary.largest
            export.export_files_csv(largest, args.largest, split=args.split_names)
        if args.file_types:
            export.export_types_csv(summary.extensions, args.file_types, args.types_sort)
    partial = interrupted or not coverage.complete
    if args.json:
        export.export_json(result.root, args.json, args.max_depth, partial=partial)
    if args.treemap:
        export.write_bytes(args.treemap, render_png(result.root, *args.treemap_size))
    if any(getattr(args, name) for name in _REPORT_FILES):
        _write_reports(args, result, interrupted)
    inventories = _write_inventories(args, result.root, coverage, interrupted, None if interrupted else cancel)
    if inventories is None:
        return INTERRUPTED
    if saved is None:
        if args.ci_summary:
            _emit(sys.stdout, _ci_scan_summary(result, coverage, interrupted) | inventories)
        return INCOMPLETE if partial else OK
    depth = comparison_depth(saved, max_depth=args.change_depth)
    rows = iter_changes(result.root, saved, coverage=coverage, interrupted=interrupted,
                        max_depth=depth, breakdown=args.breakdown)
    checks = check_growth(saved, result.root, args.growth, coverage=coverage, interrupted=interrupted) \
        if args.growth else ()
    later = ScanStamp(result.root.path, None, None if partial else result.root.size)
    report, status = _changes(args, rows, saved, later, depth, checks)
    partial = partial or saved.partial
    _emit(sys.stdout, report | {"partial": partial} | inventories)
    return INCOMPLETE if partial else status


def _growth_report(checks: tuple[GrowthCheck, ...], *, summary: bool = False) -> tuple[dict, int]:
    if not checks and not summary:
        return {}, OK
    counts = summarize_growth(checks)
    over, unknown = counts.exceeded, counts.unknown
    if summary:
        budget = {"checked": counts.checked, "exceeded": over, "unknown": unknown, "max_over_by": counts.max_over_by}
    else:
        budget = {"over": bool(over), "unknown": bool(unknown), "budgets": [dataclasses.asdict(row) for row in checks]}
    return {"growth_budget": budget}, OVER_BUDGET if over else INCOMPLETE if unknown else OK


def _ci_scan_summary(result: ScanResult, coverage: Coverage, interrupted: bool) -> dict:
    """Report an initial baseline only after its requested exports have succeeded."""
    partial = interrupted or not coverage.complete
    return {"format": "file-tree-cli/1", "kind": "scan_summary", "partial": partial, "interrupted": interrupted,
            "logical_bytes": None if partial else result.root.size, "known_bytes": coverage.known_bytes,
            "files": None if partial else result.root.file_count, "folders": None if partial else result.root.dir_count,
            "errors": len(result.errors), "warnings": len(result.warnings),
            "skipped_folders": coverage.skipped_folders, "inaccessible_folders": coverage.inaccessible_folders,
            "pending_folders": coverage.pending_folders}


def _ci_summary(page: ChangePage) -> dict:
    """Build the CI document from numeric fields only. Never copy full report rows or error messages."""
    before, after = page.before.size, page.after.size
    change = None if before is None or after is None else after - before
    return {"format": "file-tree-cli/1", "kind": "comparison_summary", "before_bytes": before, "after_bytes": after,
            "net_change": change, "partial": change is None, "max_depth": page.depth, "breakdown": page.breakdown,
            "count": page.report.count}


def _changes(args: argparse.Namespace, rows: Iterable[FolderChange], before: SavedScan, later: ScanStamp,
             depth: int | None, checks: tuple[GrowthCheck, ...]) -> tuple[dict, int]:
    filters = ChangeFilter(kind=args.kind or "all", min_change=args.min_change or 0,
                           path_contains=args.path_contains or "")
    target = args.html if args.command == "compare" else args.changes_html
    shared = args.shared_html if args.command == "compare" else args.shared_changes_html
    if args.ci_summary and target is None and shared is None and args.csv is None:
        report = ChangeReport(sum(1 for _ in filters.matching(rows)), ())
    else:
        report = collect_changes(rows, limit=args.limit, filters=filters, csv=args.csv)
    page = ChangePage(ScanStamp.snapshot(before), later, report, filters, depth, args.breakdown, checks)
    if target is not None or shared is not None:
        labels = change_labels(args.language)
        if target is not None:
            write_change_page(page, target, labels)
        if shared is not None:
            write_change_page(page, shared, labels, shared=True)
    budget, status = _growth_report(checks, summary=args.ci_summary)
    if args.ci_summary:
        return _ci_summary(page) | budget, status
    listed = [{"path": row.path, "before": row.before, "after": row.after, "change": row.change}
              for row in report.rows]
    document = {"kind": "changes", "saved": before.saved, "max_depth": depth, "count": report.count,
                "listed": len(listed), "changes": listed}
    if args.breakdown:
        document["breakdown"] = True
    return document | budget, status


def _offline_comparison(args: argparse.Namespace) -> int:
    input_root = configured_input_root()
    first = select_import(args.before, input_root=input_root)
    second = select_import(args.after, input_root=input_root)
    before = import_scan(args.before, selected=first).scan
    after = import_scan(args.after, selected=second).scan
    return _comparison_report(args, before, after)


def _comparison_report(args: argparse.Namespace, before: SavedScan, after: SavedScan) -> int:
    depth = comparison_depth(before, after, max_depth=args.max_depth)
    if before.root is None and any(rule.path for rule in getattr(args, "growth", ())):
        _error(args, ValueError("folder growth limits require single-folder scans"), "invalid_arguments")
        return INVALID_ARGUMENTS
    checks = check_growth(before, after, args.growth) if args.growth else ()
    rows = iter_saved_changes(before, after, max_depth=depth, breakdown=args.breakdown)
    _check_exports(args, before.source, after.source)
    report, status = _changes(args, rows, before, ScanStamp.snapshot(after), depth, checks)
    if not args.ci_summary:
        report.update(format="file-tree-cli/1", current=after.saved, before_root=before.root, after_root=after.root,
                      before_bytes=before.size, after_bytes=after.size, net_change=after.size - before.size)
    _emit(sys.stdout, report)
    return status


def _summary(result: ScanResult, coverage: Coverage, interrupted: bool) -> dict:
    ledger = capacity_ledger(result.root, partial=interrupted, coverage=coverage)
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
    """Run the console command; return 0/1/2/3/4/130 for success/partial/arguments/I/O/unmet limit/interruption.

    Each requested export is atomic independently. Ctrl+C stops the scan and exports its partial
    snapshot; a second Ctrl+C aborts immediately. No move or removal is offered by this entry point.
    CI summaries use one path-free JSON document and fixed error categories.
    """
    tokens = sys.argv[1:] if argv is None else argv
    try:
        # argparse also accepts unambiguous prefixes. A malformed value must never reach the log.
        summary = any("--ci-summary".startswith(token.partition("=")[0]) for token in tokens
                      if token.startswith("--ci"))
        args = _parser(summary=summary).parse_args(tokens)
    except _SummaryArgumentError:
        _emit(sys.stderr, {"kind": "error", "reason": "invalid_arguments"})
        return INVALID_ARGUMENTS
    return _execute(args)


def _execute(args: argparse.Namespace) -> int:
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
        saved = load_saved(args.compare, input_root=configured_input_root()) if getattr(args, "compare", None) else None
        if saved is not None:
            saved.check_scope(combined=bool(args.also))
        result, interrupted = _run_scan(args, cancel)
        coverage = coverage_of(result.root)
        if args.command == "scan" and (saved is not None or args.policy_source is not None):
            _check_exports(args, saved.source if saved is not None else None, args.policy_source)
        if not getattr(args, "ci_summary", False):
            _emit(sys.stdout, _summary(result, coverage, interrupted))
            if result.errors:
                _emit(sys.stderr, {"kind": "scan_errors", "entries": result.errors})
        complete = OK if coverage.complete else INCOMPLETE
        if args.command == "scan":
            complete = _reports(args, result, saved, interrupted, coverage, cancel)
        else:
            complete = _report(args, result, coverage, cancel, interrupted=interrupted) or complete
        return INTERRUPTED if interrupted or cancel.is_set() else complete
    except (KeyboardInterrupt, ScanCancelledError, ReportCancelledError):
        return INTERRUPTED
    except Exception as error:  # noqa: BLE001 - CLI boundary preserves the JSON error protocol
        _error(args, error, _failure_category(args))
        return IO_ERROR
    finally:
        signal.signal(signal.SIGINT, previous)


if __name__ == "__main__":
    raise SystemExit(main())
