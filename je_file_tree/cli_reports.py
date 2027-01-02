"""Read-only console reports for searching, disk space, development and clean-up review.

Each prints a JSON document about a finished scan. Explicit CSV options also write reports.
Clean-up candidates are listed with their risk. No cleanup is performed.
"""

from __future__ import annotations

import argparse
import heapq
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from je_file_tree.core.analysis import CATEGORIES
from je_file_tree.core.cleanup_policy import CleanupPolicy, load_policy
from je_file_tree.core.cleanup_risk import find_reviewable
from je_file_tree.core.compare import SavedScanError, read_selected_text, select_scan_input
from je_file_tree.core.content_search import ENCODINGS, ContentMatches, content_encoding, search_contents
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.dev_tools import TOOLS, ToolQuery, ToolSummary, ToolUse, dev_tools, summarise_tools
from je_file_tree.core.disks import PhysicalDisk, physical_disks
from je_file_tree.core.duplicates import DuplicateSearchCancelledError, find_duplicates, summarise_duplicates
from je_file_tree.core.export import ReportInput
from je_file_tree.core.folder_budgets import BudgetRule, BudgetTicket, observe_budgets
from je_file_tree.core.inventory_csv import write_stores
from je_file_tree.core.node import Node
from je_file_tree.core.programs import installed_programs
from je_file_tree.core.projects import (
    MAX_LOCATIONS, PROJECT_KINDS, PROJECT_ORDERS, Project, ProjectInventory, ProjectQuery, Projects,
)
from je_file_tree.core.search_terms import dependencies
from je_file_tree.core.search import (
    FILES, FOLDERS, KINDS, MatchRows, Query, SearchResult, accepts, matching_files, search,
)
from je_file_tree.core.search_export import export_matches
from je_file_tree.core.size_input import binary_size

OVER_BUDGET = 4
_POLICY_LIMIT = 256_000
_DAY = 86400.0
_PATHS_PER_GROUP = 100

Report = Callable[[argparse.Namespace, Node, Coverage, threading.Event], tuple[dict, int | None]]


def size_argument(text: str) -> int:
    """``500``, ``10K``, ``1.5G``: whole bytes, binary units."""
    try:
        return binary_size(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not a size: {text!r}") from error


def days_argument(text: str) -> float:
    """A positive number of days, in seconds."""
    try:
        days = float(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not a number of days: {text!r}") from error
    if not 0 < days <= 36500:  # noqa: PLR2004 - a hundred years
        raise argparse.ArgumentTypeError(f"not a number of days: {text!r}")
    return days * _DAY


def budget_argument(text: str) -> tuple[str, int]:
    """``PATH=SIZE``."""
    path, separator, size = text.rpartition("=")
    if not separator or not path:
        raise argparse.ArgumentTypeError(f"expected PATH=SIZE: {text!r}")
    return os.path.abspath(path), size_argument(size)


def depth_argument(text: str) -> int:
    """A depth of at least one."""
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"not a depth: {text!r}")
    return int(text)


def _match_count(text: str) -> int:
    if not text.isascii() or not text.isdigit():
        raise argparse.ArgumentTypeError(f"expected a nonnegative number of matches: {text!r}")
    return int(text)


def add_search(parser: argparse.ArgumentParser) -> None:
    """The conditions of the Search tab."""
    parser.add_argument("--name", default="", metavar="TEXT", help="text or patterns, such as '*.iso;*.zip'")
    parser.add_argument("--regex", action="store_true", help="read --name as a regular expression")
    parser.add_argument("--exclude-names", default="", metavar="TEXT", help="leave matching entries out")
    parser.add_argument("--contains", metavar="TEXT",
                        help="search inside files for literal TEXT. Add --name to narrow which files are read")
    parser.add_argument("-n", "--line-number", action="store_true",
                        help="show the first matching line number for each listed file (requires --contains)")
    parser.add_argument("--csv", metavar="FILE",
                        help="save all paths in tree order, ignoring --limit. Add -n for line numbers")
    parser.add_argument("--min-matches", type=_match_count, metavar="N",
                        help="exit 4 if a complete search finds fewer than N entries, before --limit")
    parser.add_argument("--max-matches", type=_match_count, metavar="N",
                        help="exit 4 if a complete search finds more than N entries, before --limit")
    parser.add_argument("--encoding", type=content_encoding, choices=ENCODINGS,
                        help="encoding for files without a Unicode signature (default auto, requires --contains)")
    parser.add_argument("--owner", default="", metavar="TEXT", help="part of the owner's name (records owners)")
    parser.add_argument("--min-size", type=size_argument, metavar="SIZE")
    parser.add_argument("--max-size", type=size_argument, metavar="SIZE")
    parser.add_argument("--changed-within", type=days_argument, metavar="DAYS")
    parser.add_argument("--unchanged-for", type=days_argument, metavar="DAYS")
    parser.add_argument("--type", choices=CATEGORIES)
    parser.add_argument("--kind", choices=KINDS, default=KINDS[0])
    parser.add_argument("--min-depth", type=depth_argument, metavar="N")
    parser.add_argument("--max-depth", type=depth_argument, metavar="N")


def search_query(args: argparse.Namespace) -> Query:
    """What ``search`` looks for; raises ValueError when it names no condition or an unusable one."""
    if args.min_size is not None and args.max_size is not None and args.min_size > args.max_size:
        raise ValueError("--min-size exceeds --max-size")
    if args.min_matches is not None and args.max_matches is not None and args.min_matches > args.max_matches:
        raise ValueError("--min-matches exceeds --max-matches")
    if args.min_depth is not None and args.max_depth is not None and args.min_depth > args.max_depth:
        raise ValueError("--min-depth exceeds --max-depth")
    if args.contains == "":
        raise ValueError("--contains needs nonempty text")
    if args.line_number and not args.contains:
        raise ValueError("--line-number requires --contains")
    if args.encoding is not None and not args.contains:
        raise ValueError("--encoding requires --contains")
    if args.contains and args.kind == FOLDERS:
        raise ValueError("--contains reads files and cannot be combined with --kind folders")
    query = Query(text=args.name, min_size=args.min_size, max_size=args.max_size,
                  changed_within=args.changed_within, unchanged_for=args.unchanged_for, category=args.type,
                  kind=FILES if args.contains else args.kind, regex=args.regex, exclude=args.exclude_names,
                  owner=args.owner, min_depth=args.min_depth, max_depth=args.max_depth)
    if not query.regex and dependencies(query.text):
        raise ValueError("Media, cleanup and duplicate fields require completed analyses in the graphical interface")
    if accepts(query, time.time()) is None:
        raise ValueError("search needs at least one condition")
    return query


def report_search(args: argparse.Namespace, root: Node, _coverage: Coverage,
                  cancel: threading.Event) -> tuple[dict, int | None]:
    """The largest matches, and the count and size of all of them."""
    query = search_query(args)
    if args.contains:
        return _containing(matching_files(root, query, cancel=cancel), args, cancel)
    result = search(root, query, 0 if args.ci_summary else args.limit, cancel, capture=args.csv is not None)
    if result is None or (args.csv is not None and not _save_search(result, args.csv, cancel)):
        return {}, None
    return {"kind": "search", "count": result.count, "bytes": result.size, "listed": len(result.matches),
            "matches": [_entry(node) for node in result.matches]}, 0


def _save_search(result: SearchResult, target: str | os.PathLike[str], cancel: threading.Event,
                 first_hits: ContentMatches | None = None) -> bool:
    """Preserve the CLI's interrupted-summary protocol for stops during export."""
    try:
        export_matches(result, target, cancel, first_hits=first_hits)
    except InterruptedError:
        if not cancel.is_set():
            raise
        return False
    return True


def _containing(files: Iterable[Node], args: argparse.Namespace, cancel: threading.Event) -> tuple[dict, int | None]:
    """The matching files that contain the text; files left out make the answer incomplete."""
    capture = False if args.ci_summary and args.csv is None else "lines" if args.line_number else True
    found = search_contents(files, args.contains, cancel=cancel, capture=capture, encoding=args.encoding or "auto")
    if found is None:
        return {}, None
    listed = [] if args.ci_summary else heapq.nlargest(args.limit, found.files, key=lambda node: node.size)
    lines = found.lines_for(listed, cancel) if args.line_number else {}
    if cancel.is_set():
        return {}, None
    if args.csv is not None:
        result = SearchResult(listed, found.count, found.size, MatchRows.from_files(found.files))
        if not _save_search(result, args.csv, cancel, found if args.line_number else None):
            return {}, None
    rows = [_entry(node) | ({"line": lines[node]} if node in lines else {}) for node in listed]
    contents = {"read": found.read, "not_text": found.binary, "online_only": found.online,
                "unreadable": found.unreadable, "only_beginning_read": found.shortened}
    return {"kind": "search", "count": found.count, "bytes": found.size,
            "listed": len(rows), "contents": contents, "matches": rows
            }, 1 if found.online or found.unreadable or found.shortened else 0


def add_duplicates(parser: argparse.ArgumentParser) -> None:
    """What ``duplicates`` compares."""
    parser.add_argument("--min-size", type=size_argument, default=1 << 20, metavar="SIZE")


def report_duplicates(args: argparse.Namespace, root: Node, _coverage: Coverage,
                      cancel: threading.Event) -> tuple[dict, int | None]:
    """Groups of files with the same content; reads only files of the same size."""
    try:
        if args.ci_summary:
            totals = summarise_duplicates(root, min_size=args.min_size, workers=args.workers, cancel=cancel)
            return {"groups": totals.groups, "copies": totals.copies, "extra_bytes": totals.extra,
                    "unreadable_files": totals.skipped}, 1 if totals.skipped else 0
        result = find_duplicates(root, min_size=args.min_size, workers=args.workers, cancel=cancel)
    except DuplicateSearchCancelledError:
        return {}, None
    groups = [{"bytes": group.size, "copies": len(group.files), "extra_bytes": group.extra,
               "paths": [node.path for node in group.files[:_PATHS_PER_GROUP]]}
              for group in result.groups[:args.limit]]
    return {"kind": "duplicates", "groups": len(result.groups), "extra_bytes": result.extra,
            "unreadable_files": result.skipped, "listed": len(groups), "entries": groups}, 1 if result.skipped else 0


def add_cleanup(parser: argparse.ArgumentParser) -> None:
    """Which rules ``cleanup`` uses."""
    parser.add_argument("--policy", metavar="FILE", help="a clean-up policy exported or saved as JSON")


def read_policy(path: str | None) -> CleanupPolicy:
    """The policy to list with; the built-in one without a file."""
    return _project_policy(path)[0]


def _project_policy(file: str | None) -> tuple[CleanupPolicy, ReportInput | None]:
    """Read the selected regular JSON file once and retain its actual identity for the output guards."""
    if file is None:
        return CleanupPolicy(), None
    path = Path(file)
    if path.suffix.casefold() != ".json":
        raise ValueError("a clean-up policy is a .json file")
    try:
        selected = select_scan_input(path, max_bytes=_POLICY_LIMIT)
        text, source = read_selected_text(path, selected, max_bytes=_POLICY_LIMIT)
    except SavedScanError as error:
        raise ValueError("expected an unchanged regular policy .json file of at most 256 KB") from error
    except UnicodeDecodeError as error:
        raise ValueError("a clean-up policy must use UTF-8") from error
    return load_policy(text.removeprefix("\ufeff")), source


def report_cleanup(args: argparse.Namespace, root: Node, coverage: Coverage,
                   cancel: threading.Event) -> tuple[dict, int | None]:
    """Candidates by rule, with their risk; a list to look at, never an instruction."""
    groups = find_reviewable(root, policy=args.cleanup_policy, coverage=coverage, cancel=cancel)
    if groups is None:
        return {}, None
    listed = [{"rule": group.key, "risk": group.details.risk, "minimum_days": group.details.minimum_age,
               "count": len(group.nodes), "bytes": group.size,
               "entries": [_entry(node) for node in group.nodes[:args.limit]]} for group in groups]
    return {"kind": "cleanup", "count": sum(len(group.nodes) for group in groups),
            "bytes": sum(group.size for group in groups), "groups": listed}, 0


def _location_limit(text: str) -> int:
    if text.isascii() and text.isdigit() and 1 <= int(text) <= MAX_LOCATIONS:
        return int(text)
    raise argparse.ArgumentTypeError(f"expected a location count from 1 to {MAX_LOCATIONS}")


def add_projects(parser: argparse.ArgumentParser) -> None:
    """Project detection, ranking and review-count settings."""
    parser.add_argument("--kind", choices=PROJECT_KINDS, type=str.casefold, action="append", default=[],
                        help="match any requested kind, repeat for more")
    parser.add_argument("--path-contains", default="", metavar="TEXT", help="case-insensitive project path substring")
    parser.add_argument("--min-size", type=size_argument, default=0, metavar="SIZE", help="minimum logical size")
    parser.add_argument("--sort", choices=PROJECT_ORDERS, default="size",
                        help="rank before --limit (default size), reviewable ranks by eligible logical bytes")
    parser.add_argument("--reviewable-only", action="store_true",
                        help="show projects with review candidates and list only eligible paths in their locations")
    parser.add_argument("--locations", type=_location_limit, default=0, metavar="N",
                        help=f"largest N Git and generated locations per project in JSON (1 to {MAX_LOCATIONS})")
    parser.add_argument("--locations-csv", metavar="FILE", help="all matched Git and rebuildable paths once each")
    parser.add_argument("--policy", metavar="FILE", help="saved JSON policy for manual review eligibility")
    parser.add_argument("--csv", metavar="FILE", help="save all matching projects in tree order, ignoring --limit")


def _project(row: Project, *, locations: bool) -> dict:
    entry = _entry(row.node) | {"kinds": row.kinds, "git_bytes": row.git, "generated_bytes": row.generated,
                                "other_bytes": row.other, "generated_share": row.generated_share,
                                "reviewable_count": row.reviewable.count, "reviewable_bytes": row.reviewable.size,
                                "included_in_totals": row.included_in_totals, "complete": not row.incomplete}
    if locations:
        entry["location_count"] = row.location_count
        entry["locations"] = [_entry(item.node) | {"kind": item.kind, "owner_path": item.owner.path,
                                                   "reviewable": item.reviewable,
                                                   "complete": not item.incomplete} for item in row.locations]
    return entry


def project_counts(result: Projects, *, locations: bool = True) -> dict:
    """Return only numeric counts and coverage for all matching project scopes."""
    total = result.totals
    totals = {"scopes": total.scopes, "bytes": total.size, "allocated_estimate_bytes": total.allocated,
              "git_bytes": total.git, "generated_bytes": total.generated, "other_bytes": total.other,
              "generated_share": total.generated / total.size if total.size else 0.0,
              "reviewable_count": total.review_count, "reviewable_bytes": total.review_size,
              "complete": not total.incomplete}
    if locations:
        totals["location_count"] = total.location_count
    return {"detected": result.count, "count": result.matched, "totals": totals}


def report_projects(args: argparse.Namespace, root: Node, coverage: Coverage,
                    cancel: threading.Event) -> tuple[dict, int | None]:
    """Nested projects appear separately, with filtered totals that count each named entry once."""
    query = ProjectQuery(tuple(args.kind), args.min_size, args.sort, args.path_contains,
                         reviewable_only=args.reviewable_only)
    summary = args.ci_summary
    source = ProjectInventory(root, policy=args.cleanup_policy, coverage=coverage,
                              location_limit=0 if summary else args.locations, review_limit=0)
    result = source.collect(query=query, limit=1 if summary else args.limit, cancel=cancel, csv=args.csv,
                            locations_csv=args.locations_csv)
    if result is None:
        return {}, None
    counts = project_counts(result, locations=bool(summary or args.locations or args.locations_csv))
    if summary:
        return counts, 0
    rows = []
    for row in result.rows:
        if cancel.is_set():
            return {}, None
        rows.append(_project(row, locations=bool(args.locations)))
    return counts | {"kind": "projects", "listed": len(rows), "sort": args.sort,
                     "reviewable_only": query.reviewable_only, "entries": rows}, 0


def add_dev_tools(parser: argparse.ArgumentParser) -> None:
    """Select development tools after grouping stores, so nested stores are never counted twice."""
    parser.add_argument("--tool", choices=tuple(sorted(tool.key for tool in TOOLS)), type=str.casefold,
                        action="append", default=[], help="match any requested tool, repeat for more")
    parser.add_argument("--path-contains", default="", metavar="TEXT",
                        help="match part of a store path, ignoring case, before totaling each tool")
    parser.add_argument("--min-store-size", type=size_argument, default=0, metavar="SIZE",
                        help="minimum logical size of each store, before --min-size")
    parser.add_argument("--min-size", type=size_argument, default=0, metavar="SIZE",
                        help="minimum total logical size per tool after filtering stores")
    parser.add_argument("--sort", choices=("allocated", "size"), default="allocated",
                        help="rank tools and their stores before limiting (default allocated)")
    parser.add_argument("--store-limit", type=depth_argument, default=_PATHS_PER_GROUP, metavar="N",
                        help="list up to N stores per tool (default %(default)s)")
    parser.add_argument("--csv", metavar="FILE", help="save all matching locations, ignoring both display limits")


def _tool_row(use: ToolUse, args: argparse.Namespace) -> dict:
    stores = heapq.nlargest(args.store_limit, use.nodes, key=lambda node: getattr(node, args.sort))
    return {"tool": use.tool.key, "name": use.tool.name, "bytes": use.size,
            "allocated_estimate_bytes": use.allocated, "complete": not use.incomplete,
            "store_count": len(use.nodes), "listed": len(stores),
            "stores": [_entry(node) | {"complete": node not in use.incomplete_nodes} for node in stores]}


def tool_counts(summary: ToolSummary) -> dict:
    """Summarize all selected stores without copying any tool names or paths."""
    totals = {"bytes": sum(row.size for row in summary.rows),
              "allocated_estimate_bytes": sum(row.allocated for row in summary.rows),
              "store_count": sum(row.stores for row in summary.rows),
              "complete": not any(row.incomplete for row in summary.rows)}
    return {"detected": summary.detected, "count": len(summary.rows), "totals": totals}


def report_dev_tools(args: argparse.Namespace, root: Node, coverage: Coverage,
                     cancel: threading.Event) -> tuple[dict, int | None]:
    """Tool and per-store usage from recorded paths, without invoking any external command."""
    query = ToolQuery(tuple(args.tool), args.min_size, args.path_contains, args.min_store_size)
    if args.ci_summary and args.csv is None:
        summary = summarise_tools(root, coverage=coverage, query=query, cancel=cancel)
        return ({}, None) if summary is None else (tool_counts(summary), 0)
    found = dev_tools(root, coverage=coverage, cancel=cancel)
    if found is None:
        return {}, None
    selected = query.select(found, cancel=cancel)
    if selected is None:
        return {}, None
    if args.sort == "size":
        selected.sort(key=lambda use: (-use.size, use.tool.name))
    if (args.csv is not None and
            write_stores(selected, args.csv, scan_complete=coverage.complete, cancel=cancel) is None):
        return {}, None
    counts = tool_counts(ToolSummary.from_uses(selected, detected=len(found)))
    if args.ci_summary:
        return counts, 0
    return _tool_preview(args, selected, counts, cancel)


def _tool_preview(args: argparse.Namespace, selected: list[ToolUse], counts: dict,
                  cancel: threading.Event) -> tuple[dict, int | None]:
    rows = []
    for use in selected[:args.limit]:
        if cancel.is_set():
            return {}, None
        rows.append(_tool_row(use, args))
    return counts | {"kind": "dev-tools", "listed": len(rows), "sort": args.sort, "entries": rows}, 0


def add_leftovers(_parser: argparse.ArgumentParser) -> None:
    """``leftovers`` has no conditions of its own."""


def report_leftovers(args: argparse.Namespace, root: Node, _coverage: Coverage,
                     cancel: threading.Event) -> tuple[dict, int | None]:
    """Folders no installed program seems to own, as the window lists them; a guess to check, not advice."""
    programs = installed_programs(root, cancel=cancel, leftovers=True)
    if programs is None or programs.leftovers is None:
        return {}, None
    found = programs.leftovers
    listed = [_entry(row.node) | {"place": row.place, "newest": row.newest, "holds_programs": row.holds_programs,
                                  "holds_saves": row.holds_saves} for row in found.rows[:args.limit]]
    # Without a list of installed programs every folder would look ownerless, so nothing is judged.
    return {"kind": "leftovers", "available": found.available, "count": found.count, "listed": len(listed),
            "entries": listed}, 0 if found.available else 1


def survey_disks(cancel: threading.Event) -> tuple[dict | None, str]:
    """The physical disks with their volumes' space, or a reason; ``None`` without one when interrupted."""
    survey = physical_disks(cancel=cancel)
    if survey is None:
        return None, ""
    if survey.problem:
        return {}, " ".join(part for part in (survey.problem, survey.detail) if part)
    return {"format": "file-tree-cli/1", "kind": "disks", "disks": [_disk(disk) for disk in survey.disks]}, ""


def _disk(disk: PhysicalDisk) -> dict:
    return {"device": disk.identifier, "model": disk.model, "bus": disk.bus, "media": disk.media, "bytes": disk.size,
            "health": disk.health, "temperature_celsius": disk.temperature, "wear_percent": disk.wear,
            "power_on_hours": disk.power_on_hours, "counters": disk.counters,
            "partitions": [{"index": part.index, "bytes": part.size, "kind": part.kind, "label": part.label,
                            "filesystem": part.filesystem, "volumes": [_volume(mount) for mount in part.mounts]}
                           for part in disk.partitions]}


def _volume(mount: str) -> dict:
    try:
        usage = shutil.disk_usage(mount)
    except OSError:  # locked, ejected or not readable by this user: unknown, not empty
        return {"path": mount, "bytes": None, "used": None, "free": None}
    return {"path": mount, "bytes": usage.total, "used": usage.used, "free": usage.free}


def add_budget(parser: argparse.ArgumentParser) -> None:
    """The folders and their limits."""
    parser.add_argument("--budget", type=budget_argument, action="append", required=True, metavar="PATH=SIZE",
                        help="a folder in the scan and its limit; repeat for more")


def report_budget(args: argparse.Namespace, root: Node, coverage: Coverage,
                  cancel: threading.Event) -> tuple[dict, int | None]:
    """Each folder's size against its limit; unknown sizes are never called within the limit."""
    rules = tuple(BudgetRule(f"cli-{index}", 1, path, path, limit) for index, (path, limit) in enumerate(args.budget))
    batch = observe_budgets(root, coverage, BudgetTicket(1, rules), time.time(), cancel)
    if batch is None:
        return {}, None
    seen = {observation.identity: observation for observation in batch.observations}
    rows, over, unknown = [], False, False
    for rule in rules:
        observation = seen.get(rule.identity)
        size = observation.bytes if observation is not None else None
        reason = observation.reason if observation is not None else "outside_scan"
        rows.append({"path": rule.path, "limit": rule.limit, "bytes": size, "reason": reason,
                     "over_by": None if size is None else max(0, size - rule.limit)})
        over |= size is not None and size > rule.limit
        unknown |= size is None
    code = OVER_BUDGET if over else 1 if unknown else 0
    return {"kind": "budget", "over": over, "unknown": unknown, "budgets": rows}, code


def _entry(node: Node) -> dict:
    return {"path": node.path, "folder": node.is_dir, "bytes": node.size, "allocated_estimate_bytes": node.allocated,
            "modified": node.modified}


REPORTS: dict[str, tuple[str, Callable[[argparse.ArgumentParser], None], Report]] = {
    "search": ("find entries by name, size, age, type, owner and depth", add_search, report_search),
    "duplicates": ("list files with the same content", add_duplicates, report_duplicates),
    "cleanup": ("list clean-up candidates and their risk", add_cleanup, report_cleanup),
    "projects": ("rank projects by project size, generated data, Git or other files", add_projects, report_projects),
    "dev-tools": ("rank development tools and their individual stores", add_dev_tools, report_dev_tools),
    "leftovers": ("list folders that uninstalled programs may have left behind", add_leftovers, report_leftovers),
    "budget": ("check folders against size limits", add_budget, report_budget),
}


def check_arguments(args: argparse.Namespace) -> None:
    """Refuse unusable conditions, files and limits before scanning anything."""
    if args.command == "search":
        search_query(args)
    elif args.command == "cleanup":
        args.cleanup_policy = read_policy(args.policy)
    elif args.command in ("scan", "projects"):
        if args.command == "scan" and args.policy is not None and not (
                args.inventories or args.inventory_html or args.projects_csv or args.project_locations_csv):
            raise ValueError("--policy requires --inventories, --inventory-html, --projects-csv "
                             "or --project-locations-csv with scan")
        if args.policy is None:
            args.cleanup_policy = args.policy_source = None
        else:
            args.cleanup_policy, args.policy_source = _project_policy(args.policy)
    elif args.command == "budget":
        for path, limit in args.budget:
            BudgetRule("cli", 1, path, path, limit)
