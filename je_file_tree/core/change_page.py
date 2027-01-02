"""An offline comparison, showing the same preview as the caller and all unfiltered growth checks."""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from html import escape

from je_file_tree.core import export
from je_file_tree.core.change_page_style import STYLE
from je_file_tree.core.change_report import ChangeFilter, ChangeReport
from je_file_tree.core.compare import ComparisonCancelledError, FolderChange, SavedScan, _check, folder_key
from je_file_tree.core.formatting import format_byte_share, format_change, format_count, format_size, size_base
from je_file_tree.core.growth import GrowthCheck, GrowthSummary, summarize_growth
from je_file_tree.core.node import PACE_EVERY
from je_file_tree.core.pacing import give_way

_INVISIBLE = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
_COLUMNS = ("column_path", "column_before", "saved_after", "column_change")
_BUDGET_COLUMNS = (*_COLUMNS, "budget_limit", "budget_status")
_Labels = Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ScanStamp:
    """The source shown above the table. Incomplete totals stay unknown and live scans have no saved date."""

    path: str | None
    saved: str | None
    size: int | None

    @classmethod
    def snapshot(cls, scan: SavedScan) -> ScanStamp:
        """Copy a snapshot's descriptive fields without retaining its folder index."""
        return cls(scan.root, scan.saved, None if scan.partial else scan.size)


@dataclass(frozen=True, slots=True)
class ChangePage:
    """Whole-scan totals, the requested comparison and its bounded, magnitude-ranked preview."""

    before: ScanStamp
    after: ScanStamp
    report: ChangeReport
    filters: ChangeFilter = ChangeFilter()
    depth: int | None = None
    breakdown: bool = False
    budgets: tuple[GrowthCheck, ...] = ()


def _text(value: str) -> str:
    visible = _INVISIBLE.sub(lambda match: f"\\u{ord(match[0]):04x}", value)
    return escape(visible)


def _path(value: str, labels: _Labels) -> str:
    return f'<bdi dir="auto">{_text(value or labels["changes_whole_scan"])}</bdi>'


class _FolderNames:
    """Number each displayed directory once, keeping only the names that can recur in the second table."""

    def __init__(self, labels: _Labels, shared: bool) -> None:
        self._labels = labels
        self._shared = shared
        self._checks: dict[str, int] = {}
        self._count = 0

    def render(self, path: str, *, budget: bool = False) -> str:
        if not self._shared or not path:
            return _path(path, self._labels)
        key = folder_key(path) if budget or self._checks else ""
        number = self._checks.get(key)
        if number is None:
            self._count += 1
            number = self._count
            if budget:
                self._checks[key] = number
        return _path(self._labels["delta_folder_id"].format(number=number), self._labels)


def _tone(number: int | None) -> str:
    if not number:
        return "flat"
    return "up" if number > 0 else "down"


def _number(value: int | None, missing: str, *, signed: bool = False, detail: bool = False) -> str:
    if value is None:
        return f"<span>{escape(missing)}</span>"
    display = format_change(value) if signed else format_size(value)
    exact = ("+" if value > 0 and signed else "") + format_count(value) + " B"
    extra = f"<small>{exact}</small>" if detail and abs(value) >= size_base() else ""
    return f'<span title="{exact}">{display}</span>{extra}'


def _bar(value: int | None, maximum: int) -> str:
    if not value or maximum <= 0:
        return ""
    width = min(10000, 10000 * abs(value) // maximum)
    return (f'<div class="bar {_tone(value)}" aria-hidden="true">'
            f'<i style="width:{width // 100}.{width % 100:02d}%"></i></div>')


def _stamp(source: ScanStamp, title: str, labels: _Labels, shared: bool) -> str:
    size = _number(source.size, labels["budget_unknown"], detail=True)
    card = f'<div class="card"><small>{escape(title)}</small><b>{size}</b>'
    if shared:
        return card + "</div>"
    when = labels["delta_live"] if source.saved is None else source.saved or labels["changes_unknown_time"]
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", when):
        when = re.sub(r"(?:\+00:00|Z)$", " UTC", when.replace("T", " ", 1))
    path = labels["multi_roots"] if source.path is None else source.path
    return f'{card}{_path(path, labels)}<small>{_text(when)}</small></div>'


def _relative(change: int | None, before: int | None, labels: _Labels) -> str:
    if change is None or not before:
        return ""
    if abs(change) <= before:
        percent = format_byte_share(abs(change), before)
    else:
        tenths = (abs(change) * 1000 + before // 2) // before
        percent = f"{tenths // 10:,}.{tenths % 10} %"
    arrow = "↑ " if change > 0 else "↓ " if change < 0 else ""
    return (f'<div class="rate"><small>{escape(labels["delta_baseline"])}</small>'
            f'<strong class="{_tone(change)}">{arrow}{escape(percent)}</strong></div>')


def _overview(page: ChangePage, labels: _Labels, shared: bool) -> str:
    before, after = page.before.size, page.after.size
    change = None if before is None or after is None else after - before
    warn = f'<p class="warn">{escape(labels["delta_incomplete"])}</p>' if change is None else ""
    delta = _number(change, labels["budget_unknown"], signed=True, detail=True)
    rate = _relative(change, before, labels)
    return (f'<div class="grid">{_stamp(page.before, labels["column_before"], labels, shared)}'
            f'{_stamp(page.after, labels["saved_after"], labels, shared)}'
            f'<div class="card net"><small>{escape(labels["delta_net"])}</small>'
            f'<b class="{_tone(change)}">{delta}</b>{rate}</div></div>{warn}')


def _scope(page: ChangePage, labels: _Labels, shared: bool) -> str:
    filters = page.filters
    fields = [("saved_kind", labels["saved_kind_" + filters.kind]),
              ("saved_depth", labels["saved_all_levels"] if page.depth is None else str(page.depth))]
    if filters.path_contains:
        fields.append(("saved_path", labels["delta_hidden"] if shared else filters.path_contains))
    if filters.min_change:
        fields.append(("saved_minimum", format_count(filters.min_change) + " B"))
    items = "".join(f"<li>{escape(labels[name])} · <bdi>{_text(value)}</bdi></li>" for name, value in fields)
    return f'<ul class="meta">{items}</ul>'


def _table(keys: Sequence[str], labels: _Labels, title: str) -> str:
    headings = "".join(f'<th scope="col">{escape(labels[key])}</th>' for key in keys)
    target = ' id="check-rows"' if title == "delta_growth" else ""
    return (f'<div class="scroll"><table class="{title}" aria-label="{escape(labels[title])}">'
            f'<thead><tr>{headings}</tr></thead><tbody{target}>')


def _cell(label: str, content: str, style: str = "") -> str:
    return f'<td data-label="{escape(label)}" class="{style}">{content}</td>'


def _row(row: FolderChange, maximum: int, labels: _Labels, names: _FolderNames) -> str:
    before = _cell(labels["column_before"], _number(row.before, labels["changes_new"]))
    after = _cell(labels["saved_after"], _number(row.after, labels["changes_gone"]))
    size = _number(row.change, "", signed=True) + _bar(row.change, maximum)
    change = _cell(labels["column_change"], size, "amount " + _tone(row.change))
    return f'<tr><th scope="row">{names.render(row.path)}</th>{before}{after}{change}</tr>'


def growth_reason(reason: str, labels: _Labels) -> str:
    """Describe an unknown growth measurement consistently on screen and in HTML."""
    if reason == "missing":
        return labels["delta_unknown_path"]
    side, _, issue = reason.partition("_")
    source = labels["column_before" if side == "before" else "saved_after"]
    issues = {"depth_limit": "delta_depth", "linked": "budget_reason_linked", "not_folder": "budget_reason_not_folder"}
    why = labels[issues.get(issue, "budget_reason_incomplete")]
    return f"{source} · {why}"


def _budget(row: GrowthCheck, labels: _Labels, names: _FolderNames) -> str:
    unknown = labels["budget_unknown"]
    before = _number(row.before_bytes, unknown if row.reason else labels["changes_new"])
    after = _number(row.after_bytes, unknown if row.reason else labels["changes_gone"])
    if row.reason or row.over_by is None:
        status = "unknown"
        result = f'<span class="badge">{escape(unknown)}</span>'
        if row.reason:
            result += f'<small>{escape(growth_reason(row.reason, labels))}</small>'
    elif row.over_by:
        status = "over"
        result = (f'<span class="badge over">{escape(labels["budget_over"])}</span>'
                  f'<small>{escape(labels["budget_excess"])} {_number(row.over_by, "", detail=True)}</small>')
    else:
        status = "within"
        result = f'<span class="badge ok">{escape(labels["budget_within"])}</span>'
    change = _cell(labels["column_change"], _number(row.change, unknown, signed=True), "amount " + _tone(row.change))
    return (f'<tr data-check="{status}"><th scope="row">{names.render(row.path, budget=True)}</th>'
            f'{_cell(labels["column_before"], before)}{_cell(labels["saved_after"], after)}{change}'
            f'{_cell(labels["budget_limit"], _number(row.limit, "", detail=True))}'
            f'{_cell(labels["budget_status"], result, "result")}</tr>')


def _limit_controls(counts: GrowthSummary, labels: _Labels) -> str:
    """Offer only populated categories. The native radio group needs no script or external resource."""
    choices = (("all", "delta_limit_all", counts.checked), ("over", "budget_over", counts.exceeded),
               ("unknown", "budget_unknown", counts.unknown), ("within", "budget_within", counts.within))
    if counts.checked in (counts.exceeded, counts.unknown, counts.within):
        return ""
    parts = [f'<fieldset class="checks"><legend>{escape(labels["delta_show_limits"])}</legend>']
    for status, label, count in choices:
        if count:
            selected = " checked" if status == "all" else ""
            parts.append(f'<input type="radio" name="limits" id="show-{status}" aria-controls="check-rows"{selected}>'
                         f'<label for="show-{status}">{escape(labels[label])} <b>{format_count(count)}</b></label>')
    parts.append(f'<p class="print-hint">{escape(labels["delta_print_limits"])}</p>')
    return "".join(parts)


def _limits(page: ChangePage, labels: _Labels, names: _FolderNames,
            cancel: threading.Event | None) -> Iterator[str]:
    counts = summarize_growth(page.budgets, cancel=cancel)
    summary = labels["saved_limit_stats"].format(count=format_count(counts.checked),
                                                 over=format_count(counts.exceeded),
                                                 unknown=format_count(counts.unknown))
    controls = _limit_controls(counts, labels)
    yield (f'<section><header><div class="heading"><h2>{escape(labels["delta_growth"])}</h2>'
           f'<a href="#changes" class="jump">{escape(labels["delta_jump_changes"])} '
           f'<span aria-hidden="true">↓</span></a></div>'
           f'<p class="tally">{escape(summary)}</p><p class="muted">{escape(labels["delta_budget_note"])}</p>'
           f'</header>{controls}{_table(_BUDGET_COLUMNS, labels, "delta_growth")}')
    for check in page.budgets:
        yield _budget(check, labels, names)
    yield "</tbody></table></div>" + ("</fieldset>" if controls else "") + "</section>"


def _pieces(page: ChangePage, labels: _Labels, shared: bool, cancel: threading.Event | None) -> Iterator[str]:
    names = _FolderNames(labels, shared)
    title = escape(labels["delta_title"])
    yield (f'<!doctype html><html lang="{escape(labels["language"])}"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
           'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
           f'<title>FileTree · {title}</title><style>{STYLE}</style></head><body><main>'
           '<div class="brand"><span class="logo" aria-hidden="true"><i></i><i></i><i></i></span>FileTree</div>'
           f'<header class="heading"><h1>{title}</h1><small>{escape(labels["report_bytes"])}</small></header>'
           f'{_overview(page, labels, shared)}')
    if shared:
        yield f'<p class="note">{escape(labels["delta_shared_note"])}</p>'
    if page.budgets:
        yield from _limits(page, labels, names, cancel)
    rows = page.report.rows
    count = labels["saved_matches"].format(shown=format_count(len(rows)), count=format_count(page.report.count))
    note = labels["saved_breakdown_hint"] if page.breakdown else labels["delta_overlap"]
    yield (f'<section><header><div class="heading"><h2 id="changes" tabindex="-1">{escape(labels["tab_changes"])}</h2>'
           f'<span>{escape(count)}</span></div><p class="muted">{escape(labels["delta_order"])}</p>'
           f'{_scope(page, labels, shared)}</header><p class="note">{escape(note)}</p>')
    if rows:
        yield _table(_COLUMNS, labels, "tab_changes")
        maximum = abs(rows[0].change)
        for row in rows:
            yield _row(row, maximum, labels, names)
        yield "</tbody></table></div>"
    else:
        yield f'<p class="empty">{escape(labels["delta_empty"])}</p>'
    yield "</section></main></body></html>"


def write_change_page(page: ChangePage, target: str | os.PathLike[str], labels: _Labels, *,
                      cancel: threading.Event | None = None, shared: bool = False) -> None:
    """Write an atomic UTF-8 report. Shared copies omit paths, saved times and literal path filters."""
    with export._atomic_file(target, encoding="utf-8", cancel=cancel, cancelled=ComparisonCancelledError) as stream:
        for index, piece in enumerate(_pieces(page, labels, shared, cancel)):
            if index % PACE_EVERY == 0:
                _check(cancel)
                give_way()
            stream.write(piece)
