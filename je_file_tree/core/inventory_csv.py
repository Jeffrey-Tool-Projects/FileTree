"""Stable CSV columns for sharing complete project and development tool inventories."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from je_file_tree.core import export
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way

if TYPE_CHECKING:
    from je_file_tree.core.dev_tools import ToolUse
    from je_file_tree.core.projects import Project, ProjectLocation

PROJECT_COLUMNS = ("path", "kinds", "size_bytes", "allocated_estimate_bytes", "generated_bytes", "generated_share",
                   "git_bytes", "other_bytes", "reviewable_count", "included_in_totals", "complete", "scan_complete",
                   "reviewable_bytes", "location_count")
STORE_COLUMNS = ("tool", "name", "path", "size_bytes", "allocated_estimate_bytes", "share_of_tool",
                 "complete", "scan_complete")
LOCATION_COLUMNS = ("project_path", "owner_path", "path", "kind", "size_bytes", "allocated_estimate_bytes",
                    "share_of_project", "reviewable", "complete", "scan_complete")
LocationWriter = Callable[[Node, "ProjectLocation"], None]


def _location(project: Node, entry: ProjectLocation, scan_complete: bool) -> list[str]:
    node = entry.node
    share = node.size / project.size if project.size else 0.0
    return [project.path or "", entry.owner.path or "", node.path or "", entry.kind, str(node.size),
            str(node.allocated), str(share), str(int(entry.reviewable)), str(int(not entry.incomplete)),
            str(int(scan_complete))]


@contextmanager
def location_writer(target: str | os.PathLike[str] | None, *, scan_complete: bool,
                    cancel: threading.Event | None = None) -> Iterator[LocationWriter | None]:
    """Write a location once under its outermost matching project, retaining the nearest owner."""
    if target is None:
        yield None
        return
    with export.table_csv_writer(LOCATION_COLUMNS, target, cancel=cancel) as write:
        def location(project: Node, entry: ProjectLocation) -> None:
            write(_location(project, entry, scan_complete))

        yield location


def write_locations(rows: Iterable[Project], target: str | os.PathLike[str], *, scan_complete: bool,
                    cancel: threading.Event | None = None) -> int | None:
    """Reuse full outer accounts only. A truncated account must be surveyed again."""
    def entries() -> Iterator[list[str]]:
        for row in rows:
            if not row.included_in_totals:
                continue
            if len(row.locations) != row.location_count:
                raise ValueError("Project location preview is incomplete")
            for item in row.locations:
                yield _location(row.node, item, scan_complete)

    return _write(LOCATION_COLUMNS, entries(), target, cancel)


def _write(header: tuple[str, ...], rows: Iterable[list[str]], target: str | os.PathLike[str],
           cancel: threading.Event | None) -> int | None:
    try:
        return export.export_table_csv(header, rows, target, cancel=cancel)
    except InterruptedError:
        if cancel is not None and cancel.is_set():
            return None
        raise


def write_projects(rows: Iterable[Project], target: str | os.PathLike[str], *, scan_complete: bool,
                   cancel: threading.Event | None = None) -> int | None:
    """Stream every matching row, marking the outermost scopes that form the disjoint totals."""
    def entries() -> Iterator[list[str]]:
        for row in rows:
            yield [row.node.path or "", ",".join(row.kinds), str(row.node.size), str(row.node.allocated),
                   str(row.generated), str(row.generated_share), str(row.git), str(row.other),
                   str(row.reviewable.count), str(int(row.included_in_totals)), str(int(not row.incomplete)),
                   str(int(scan_complete)), str(row.reviewable.size), str(row.location_count)]

    return _write(PROJECT_COLUMNS, entries(), target, cancel)


def write_stores(uses: Iterable[ToolUse], target: str | os.PathLike[str], *, scan_complete: bool,
                 partial: bool = False, cancel: threading.Event | None = None) -> int | None:
    """One row per outer store, keeping per-location coverage separate from scan-wide coverage."""
    def entries() -> Iterator[list[str]]:
        for use in uses:
            for node in use.nodes:
                give_way()
                complete = not partial and node not in use.incomplete_nodes
                share = node.size / use.size if use.size else 0.0
                yield [use.tool.key, use.tool.name, node.path or "", str(node.size), str(node.allocated),
                       str(share), str(int(complete)), str(int(scan_complete and not partial))]

    return _write(STORE_COLUMNS, entries(), target, cancel)
