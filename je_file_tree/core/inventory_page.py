"""Script-free engineering usage summary drawn only from counts and built-in tool names."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
import os
import threading

from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.dev_tools import TOOLS, ToolFootprint, ToolSummary, ToolUse, summarise_tools
from je_file_tree.core.export import write_bytes
from je_file_tree.core.formatting import format_byte_share, format_count, format_size, size_base
from je_file_tree.core.inventory_page_style import STYLE
from je_file_tree.core.node import Node
from je_file_tree.core.projects import ProjectInventory, Projects
from je_file_tree.core.report import ReportCancelledError, check_cancel

_TOOL_NAMES = {tool.key: tool.name for tool in TOOLS}
_Labels = Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ProjectBreakdown:
    """All project matches but only the outermost ones contribute to the byte totals."""

    count: int
    scopes: int
    size: int
    allocated: int
    generated: int
    git: int
    other: int
    review_count: int
    review_size: int


@dataclass(frozen=True, slots=True)
class InventoryPage:
    """An immutable snapshot without the tree, project identities, errors, commands or scan settings."""

    projects: ProjectBreakdown
    tools: tuple[ToolFootprint, ...]
    known_bytes: int
    skipped: int
    inaccessible: int
    pending: int
    incomplete: bool
    stopped: bool

    @classmethod
    def from_results(cls, projects: Projects, tools: Sequence[ToolUse] | ToolSummary, coverage: Coverage, *,
                     stopped: bool = False) -> InventoryPage:
        """Reuse complete unfiltered inventories, even when the project preview contains just one row."""
        t = projects.totals
        summary = ProjectBreakdown(projects.count, t.scopes, t.size, t.allocated, t.generated, t.git, t.other,
                                   t.review_count, t.review_size)
        totals = tools if isinstance(tools, ToolSummary) else ToolSummary.from_uses(tools)
        if any(row.key not in _TOOL_NAMES for row in totals.rows):
            raise ValueError("The inventory page only supports built-in tools")
        rows = sorted(totals.rows, key=lambda row: (-row.allocated, -row.size, row.key))
        incomplete = (stopped or not coverage.complete or projects.incomplete or t.incomplete
                      or any(row.incomplete for row in rows))
        return cls(summary, tuple(rows), coverage.known_bytes, coverage.skipped_folders,
                   coverage.inaccessible_folders, coverage.pending_folders, incomplete, stopped)


def prepare_inventory(root: Node, *, policy: CleanupPolicy | None = None, coverage: Coverage | None = None,
                      stopped: bool = False, cancel: threading.Event | None = None) -> InventoryPage:
    """Derive the inventory from the current scan on a worker, without reopening any files."""
    if coverage is None:
        coverage = coverage_of(root, cancel=cancel)
    if coverage is None:
        raise ReportCancelledError
    source = ProjectInventory(root, policy, partial=stopped, coverage=coverage, review_limit=0)
    projects = source.collect(limit=1, cancel=cancel)
    if projects is None:
        raise ReportCancelledError
    tools = summarise_tools(root, coverage=coverage, cancel=cancel)
    if tools is None:
        raise ReportCancelledError
    return InventoryPage.from_results(projects, tools, coverage, stopped=stopped)


def _size(value: int) -> str:
    exact = f"<small>{format_count(value)} B</small>" if value >= size_base() else ""
    return f'<span class="size"><strong>{format_size(value)}</strong>{exact}</span>'


def _metric(label: str, value: str) -> str:
    return f"<div><dt>{label}</dt><dd>{value}</dd></div>"


def _overview(page: InventoryPage, text: _Labels) -> str:
    status = "inv_stopped" if page.stopped else "project_partial" if page.incomplete else "inv_complete"
    flag = "warning" if page.incomplete else "complete"
    totals = (_metric(text["inv_known"], _size(page.known_bytes))
              + _metric(text["inv_projects"], _size(page.projects.size))
              + _metric(text["inv_tools"], _size(sum(row.size for row in page.tools))))
    gaps = ""
    if page.incomplete:
        counters = (_metric(text["report_skipped"], format_count(page.skipped))
                    + _metric(text["report_denied"], format_count(page.inaccessible))
                    + _metric(text["report_pending"], format_count(page.pending)))
        gaps = f'<aside><p>{text["inv_gaps"]}</p><dl>{counters}</dl></aside>'
    return (f'<header><div class="mast"><b class="brand">FileTree</b><b class="{flag}">{text[status]}</b></div>'
            f'<h1>{text["inv_title"]}</h1><p>{text["inv_privacy"]}</p>{gaps}</header>'
            f'<section class="overview"><dl>{totals}</dl><p>{text["inv_overlap"]}</p></section>')


def _breakdown(projects: ProjectBreakdown, text: _Labels) -> str:
    items = (("generated", projects.generated), ("git", projects.git), ("other", projects.other))
    bar, legend = [], []
    for key, size in items:
        width = size / projects.size * 100 if projects.size else 0
        bar.append(f'<i class="{key}" style="width:{width:.6f}%"></i>')
        share = escape(format_byte_share(size, projects.size))
        label = f'<i class="{key}"></i>{text["project_" + key]}'
        legend.append(_metric(label, f'{_size(size)}<span class="share">{share}</span>'))
    return (f'<div class="bar" aria-hidden="true">{"".join(bar)}</div>'
            f'<dl class="legend">{"".join(legend)}</dl>')


def _projects(page: InventoryPage, text: _Labels) -> str:
    p = page.projects
    heading = f'<h2>{text["inv_projects"]}</h2>'
    if not p.count:
        return f'<section>{heading}<p>{text["inv_no_projects"]}</p></section>'
    summary = (_metric(text["inv_detected"], format_count(p.count))
               + _metric(text["inv_outer"], format_count(p.scopes))
               + _metric(text["inv_disk"], _size(p.allocated)))
    if page.stopped:
        review = f'<p>{text["inv_no_review"]}</p>'
    else:
        review = (f'<div class="review"><div><b>{text["project_review_size"]}</b>{_size(p.review_size)}</div>'
                  f'<div><b>{text["project_reviewable"]} &nbsp; {format_count(p.review_count)}</b>'
                  f'<p>{text["inv_review"]}</p></div></div>')
    return (f'<section>{heading}<p>{text["inv_scope"]}</p><dl class="summary">{summary}</dl>'
            f'{_breakdown(p, text)}{review}</section>')


def _tool_cells(stores: int, size: int, allocated: int, text: _Labels) -> str:
    values = (("dev_tools_stores", format_count(stores)), ("inv_logical", _size(size)), ("inv_disk", _size(allocated)))
    return "".join(f'<td role="cell"><span class="field" aria-hidden="true">{text[key]}</span>{value}</td>'
                   for key, value in values)


def _tool_row(row: ToolFootprint, maximum: int, text: _Labels) -> str:
    width = 100 * row.allocated / maximum if maximum else 0
    warning = f'<small class="partial">{text["project_partial"]}</small>' if row.incomplete else ""
    name = escape(_TOOL_NAMES[row.key])
    meter = f'<div class="meter" aria-hidden="true"><i style="width:{width:.6f}%"></i></div>'
    return (f'<tr role="row"><th scope="row" role="rowheader">{name}{warning}{meter}</th>'
            f'{_tool_cells(row.stores, row.size, row.allocated, text)}</tr>')


def _tools(page: InventoryPage, text: _Labels) -> str:
    heading = f'<h2>{text["inv_tools"]}</h2>'
    if not page.tools:
        return f'<section>{heading}<p>{text["inv_no_tools"]}</p></section>'
    fields = ("dev_tools_tool", "dev_tools_stores", "inv_logical", "inv_disk")
    columns = "".join(f'<th scope="col" role="columnheader">{text[key]}</th>' for key in fields)
    maximum = max(row.allocated for row in page.tools)
    rows = "".join(_tool_row(row, maximum, text) for row in page.tools)
    cells = _tool_cells(sum(row.stores for row in page.tools), sum(row.size for row in page.tools),
                        sum(row.allocated for row in page.tools), text)
    totals = (f'<tr class="total" role="row"><th scope="row" role="rowheader">{text["inv_total"]}</th>'
              f'{cells}</tr>')
    return (f'<section>{heading}<table role="table"><caption>{text["inv_bars"]}</caption>'
            f'<thead role="rowgroup"><tr role="row">{columns}</tr></thead>'
            f'<tbody role="rowgroup">{rows}{totals}</tbody></table></section>')


def write_inventory_page(page: InventoryPage, labels: _Labels, target: str | os.PathLike[str], *,
                         cancel: threading.Event | None = None) -> int:
    """Publish one self-contained HTML file atomically. Only escaped catalogue labels and totals are shown."""
    if cancel is not None:
        check_cancel(cancel)
    text = {key: escape(value) for key, value in labels.items()}
    policy = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    html = (f'<!doctype html><html lang="{text["language"]}"><head><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>FileTree · {text["inv_title"]}</title><style>{STYLE}</style></head><body><main>'
            f'{_overview(page, text)}{_projects(page, text)}{_tools(page, text)}'
            f'<footer><b>FileTree</b><span>1 KB = {size_base():,} B</span></footer></main></body></html>\n')
    write_bytes(target, html.encode("utf-8"), cancel=cancel, cancelled=ReportCancelledError)
    return 1
