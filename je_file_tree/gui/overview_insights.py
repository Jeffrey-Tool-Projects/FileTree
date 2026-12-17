"""The eight overview cards, computed from results that are already on screen. No filesystem work.

Each card leads to the page or tool that explains it in one click (two counting the overview itself):
capacity → space map, cleanable → smart clean-up, duplicates → duplicate files, media → pictures and
videos, large files → largest files, recently changed → file ages, problems → problem list, and
waiting review → the review queue. A number that is not known yet says so instead of showing zero.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from je_file_tree.core.analysis import AgeStat, CategoryStat
from je_file_tree.core.formatting import format_count, format_share, format_size
from je_file_tree.core.node import Node

CARDS = ("capacity", "cleanable", "duplicates", "media", "large", "recent", "anomalies", "review")
# Where each card leads: a result page key, or a launcher key (see ``layout_profiles.LAUNCHERS``).
TARGETS = {"capacity": "chart", "cleanable": "cleanup", "duplicates": "duplicates", "media": "media",
           "large": "largest", "recent": "age", "anomalies": "problems", "review": "review"}
LARGE_FILE = 1 << 30  # a "large file" card counts files of at least 1 GiB among the listed largest
_MEDIA = ("images", "video")


@dataclass(frozen=True, slots=True)
class InsightSources:
    """Everything the cards read, copied from the published results by the caller."""

    root: Node | None = None
    disk_used: int | None = None
    disk_total: int | None = None
    cleanable: tuple[int, int] | None = None  # count, logical bytes; None: not analysed yet
    cleanup_running: bool = False
    duplicate_groups: int | None = None  # None: no completed search
    duplicate_extra: int = 0
    categories: Sequence[CategoryStat] = ()
    largest: Sequence[Node] = ()
    ages: Sequence[AgeStat] = ()
    errors: int = 0
    partial: bool = False
    temp_folders: int = 0  # recognised temporary folders holding an unusual amount
    review: int = 0


@dataclass(frozen=True, slots=True)
class Insight:
    """One card: its value, a short explanation and where clicking it leads."""

    key: str
    value: str
    detail: str
    target: str
    known: bool


def insights(sources: InsightSources, unit: str, tr) -> list[Insight]:
    """The cards in ``CARDS`` order; ``tr`` translates keys (passed in so this stays free of Qt)."""
    cards = []
    for key in CARDS:
        value = _VALUES[key](sources, unit, tr)
        if value is None:
            cards.append(Insight(key, "—", tr("insight_unknown"), TARGETS[key], False))
        else:
            text, detail, known = value
            cards.append(Insight(key, text, detail, TARGETS[key], known))
    return cards


def _capacity(s: InsightSources, unit: str, tr):
    if s.root is None:
        return None
    if s.disk_used is not None and s.disk_total:
        detail = tr("insight_capacity_disk", share=format_share(s.disk_used / s.disk_total),
                    total=format_size(s.disk_total, unit))
    else:
        detail = tr("insight_capacity_scan", files=format_count(s.root.file_count))
    return format_size(s.root.size, unit), detail, True


def _cleanable(s: InsightSources, unit: str, tr):
    if s.cleanable is None:
        return "—", tr("insight_running" if s.cleanup_running else "insight_not_analysed"), False
    count, size = s.cleanable
    return format_size(size, unit), tr("insight_items", count=format_count(count)), True


def _duplicates(s: InsightSources, unit: str, tr):
    if s.duplicate_groups is None:
        return "—", tr("insight_not_searched"), False
    return format_size(s.duplicate_extra, unit), tr("insight_groups", count=format_count(s.duplicate_groups)), True


def _media(s: InsightSources, unit: str, tr):
    if s.root is None:
        return None
    media = [stat for stat in s.categories if stat.category in _MEDIA]
    size, count = sum(stat.size for stat in media), sum(stat.count for stat in media)
    return format_size(size, unit), tr("insight_files", count=format_count(count)), True


def _large(s: InsightSources, unit: str, tr):
    if s.root is None:
        return None
    large = [node for node in s.largest if node.size >= LARGE_FILE]
    detail = tr("insight_large_detail", size=format_size(sum(node.size for node in large), unit),
                limit=format_size(LARGE_FILE, unit))
    return format_count(len(large)), detail, True


def _recent(s: InsightSources, unit: str, tr):
    recent = next((stat for stat in s.ages if stat.age == "month"), None)
    if recent is None:
        return None
    return format_size(recent.size, unit), tr("insight_recent_detail", count=format_count(recent.count)), True


def _anomalies(s: InsightSources, unit: str, tr):
    if s.root is None:
        return None
    detail = tr("insight_partial" if s.partial else "insight_problems")
    if s.temp_folders:
        detail += " · " + tr("insight_temp", count=format_count(s.temp_folders))
    return format_count(s.errors + s.temp_folders), detail, True


def _review(s: InsightSources, unit: str, tr):
    return format_count(s.review), tr("insight_review_detail"), True


_VALUES = {"capacity": _capacity, "cleanable": _cleanable, "duplicates": _duplicates, "media": _media,
           "large": _large, "recent": _recent, "anomalies": _anomalies, "review": _review}
