"""Capacity events from saved scans: daily increments, fast-growing folders and their likely causes,
temporary-folder anomalies and space that came back soon after a clean-up.

Every finding carries the evidence it rests on (the folder, the sizes, the rule or name that matched),
so the window can say *why* it thinks so; the cause is an inference from names and recorded sizes, not
knowledge of which program wrote the data. Nothing here reads the disk or changes files.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fnmatch import fnmatchcase

from je_file_tree.core.node import Node

GROWTH_SHARE = 0.25  # a folder grew fast when it gained a quarter of its earlier size...
GROWTH_BYTES = 1 << 30  # ...and at least 1 GiB, or doubled from nothing worth mentioning
TEMP_SHARE = 0.05
TEMP_BYTES = 2 << 30
SURGE_SHARE = 0.5
SURGE_DAYS = 7
# Name patterns that explain growth, checked in order (case-insensitive, any path segment).
_CAUSES = (
    ("downloads", ("downloads",)),
    ("recordings", ("videos", "captures", "obs", "recordings", "shadowplay", "geforce now")),
    ("games", ("steamapps", "epic games", "battle.net", "riot games", "xboxgames", "ubisoft*")),
    ("caches", ("cache", "caches", "*cache", "cachestorage", "code cache", "gpucache", "shadercache")),
    ("temporary", ("temp", "tmp")),
    ("development", ("node_modules", ".gradle", ".m2", "target", "build", ".venv", "venv", "__pycache__")),
    ("ai_models", (".ollama", "huggingface", "lm-studio", ".lmstudio", "comfyui")),
    ("backups", ("backup", "backups", "mobilesync")),
    ("virtual_disks", ("*.vhdx", "*.vhd", "*.vmdk", "*.qcow2", "docker", "wsl")),
)
# Path endings compared with scanned paths; nothing is created or written in them.
_TEMP_PATHS = ("appdata/local/temp", "windows/temp", "/tmp", "/var/tmp")  # noqa: S108  # NOSONAR


@dataclass(frozen=True, slots=True)
class DailyChange:
    """Net root size change from the last scan of the previous observed day to the last scan of ``day``."""

    day: date
    change: int
    scans: int


def daily_increments(observations: Sequence[tuple[datetime, int]]) -> list[DailyChange]:
    """Per local day, the change between consecutive days' last observations (oldest day first)."""
    last: dict[date, tuple[datetime, int, int]] = {}
    for moment, size in sorted(observations):
        day = moment.astimezone().date()
        count = last[day][2] + 1 if day in last else 1
        last[day] = (moment, size, count)
    days = sorted(last)
    return [DailyChange(day, last[day][1] - last[previous][1], last[day][2])
            for previous, day in zip(days, days[1:], strict=False)]


@dataclass(frozen=True, slots=True)
class Cause:
    """A likely reason with the evidence that suggested it."""

    kind: str  # a key of ``_CAUSES``, "new_folder" or "unknown"
    evidence: str  # the matching name or pattern


def infer_cause(path: str, before: int | None) -> Cause:
    """The likeliest reason a folder grew, from its name segments; a folder absent before is new."""
    segments = [part.casefold() for part in path.replace("\\", "/").split("/") if part]
    for kind, patterns in _CAUSES:
        for segment in reversed(segments):
            for pattern in patterns:
                if fnmatchcase(segment, pattern):
                    return Cause(kind, segment)
    if before is None:
        return Cause("new_folder", segments[-1] if segments else path)
    return Cause("unknown", segments[-1] if segments else path)


@dataclass(frozen=True, slots=True)
class FastGrowth:
    """A folder that grew fast between two scans, with its likely cause."""

    folder: str
    before: int | None
    after: int
    cause: Cause

    @property
    def change(self) -> int:
        """Bytes gained (all of ``after`` for a new folder)."""
        return self.after - (self.before or 0)


def fast_growth(changes: Sequence[tuple[str, int | None, int | None]], *, watched: Sequence[str] = (),
                share: float = GROWTH_SHARE, minimum: int = GROWTH_BYTES) -> list[FastGrowth]:
    """Folders that gained at least ``minimum`` bytes and ``share`` of their earlier size, largest first.

    ``watched`` folders (exact path or any parent of the folder) are reported at any growth over zero.
    Folders whose later size is unknown are never reported.
    """
    found = []
    for folder, before, after in changes:
        if after is None:
            continue
        gained = after - (before or 0)
        is_watched = any(_within(folder, place) for place in watched)
        if gained <= 0 or not is_watched and (gained < minimum or before and gained < share * before):
            continue
        found.append(FastGrowth(folder, before, after, infer_cause(folder, before)))
    found.sort(key=lambda row: (-row.change, row.folder))
    return found


def _within(folder: str, place: str) -> bool:
    folder, place = folder.replace("\\", "/").rstrip("/").casefold(), place.replace("\\", "/").rstrip("/").casefold()
    return folder == place or folder.startswith(place + "/")


@dataclass(frozen=True, slots=True)
class TempAnomaly:
    """A temporary folder larger than ``TEMP_BYTES`` or ``TEMP_SHARE`` of the scan."""

    path: str
    size: int
    share: float


def temp_anomalies(root: Node, *, minimum: int = TEMP_BYTES, share: float = TEMP_SHARE) -> list[TempAnomaly]:
    """Recognised temporary folders in the scan that hold an unusual amount (checked without recursion)."""
    found = []
    folders = [root]
    while folders:
        folder = folders.pop()
        for child in folder.children:
            if not child.is_dir or child.is_link:
                continue
            path = child.path or ""
            normal = path.replace("\\", "/").casefold().rstrip("/")
            if any(normal.endswith(temp) for temp in _TEMP_PATHS):
                part = child.size / root.size if root.size else 0.0
                if child.size >= minimum or part >= share and child.size > 0:
                    found.append(TempAnomaly(path, child.size, part))
            else:
                folders.append(child)
    return sorted(found, key=lambda row: -row.size)


@dataclass(frozen=True, slots=True)
class Surge:
    """Space that came back within ``SURGE_DAYS`` after a clean-up freed it."""

    cleaned_at: datetime
    freed: int
    regrown: int
    scanned_at: datetime


def surge_after_cleanup(cleanups: Sequence[tuple[datetime, int]], observations: Sequence[tuple[datetime, int]], *,
                        share: float = SURGE_SHARE, days: int = SURGE_DAYS) -> list[Surge]:
    """Clean-ups (time, bytes moved) after which the root grew back at least ``share`` of them within ``days``.

    The size just before the clean-up is the last observation before it; the regrowth is measured to
    each later observation within the window, and the largest one is reported.
    """
    ordered = sorted(observations)
    found = []
    for cleaned_at, freed in sorted(cleanups):
        if freed <= 0:
            continue
        earlier = [size for moment, size in ordered if moment <= cleaned_at]
        later = [(moment, size) for moment, size in ordered
                 if cleaned_at < moment <= cleaned_at + timedelta(days=days)]
        if not earlier or not later:
            continue
        low = earlier[-1] - freed
        moment, size = max(later, key=lambda row: row[1])
        if size - low >= share * freed:
            found.append(Surge(cleaned_at, freed, size - low, moment))
    return found


@dataclass(frozen=True, slots=True)
class Finding:
    """Something worth a notification after a scan: a large temp folder or space that came back."""

    kind: str  # "temp" or "surge"
    key: str  # stable identity, so the same finding is announced once
    path: str
    size: int


def cleanup_batches(records: Sequence) -> list[tuple[datetime, int]]:
    """(time, bytes moved) per operation-journal batch of successful Recycle Bin moves under no root filter."""
    batches: dict[str, tuple[datetime, int]] = {}
    for record in records:
        if record.outcome.status != "moved" or not record.logical:
            continue
        moment = datetime.fromisoformat(record.timestamp)
        earlier = batches.get(record.batch)
        batches[record.batch] = (max(moment, earlier[0]) if earlier else moment,
                                 record.logical + (earlier[1] if earlier else 0))
    return sorted(batches.values())


def findings(root: Node, observations: Sequence[tuple[datetime, int]], cleanups: Sequence[tuple[datetime, int]]
             ) -> list[Finding]:
    """Temp anomalies in ``root`` and regrowth after clean-ups seen in this root's saved scan sizes."""
    found = [Finding("temp", f"temp:{row.path}", row.path, row.size) for row in temp_anomalies(root)]
    for surge in surge_after_cleanup(cleanups, observations):
        found.append(Finding("surge", f"surge:{root.path}:{surge.cleaned_at.isoformat()}", root.path or "",
                             surge.regrown))
    return found
