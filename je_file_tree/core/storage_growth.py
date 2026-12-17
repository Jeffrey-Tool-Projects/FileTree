"""Attribute historical changes to the folders directly holding the affected files."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.compare import SavedScan, folder_key
from je_file_tree.core.history import HistoryCancelledError, ScanHistory, load_history
from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way
from je_file_tree.core.snapshot import unpack_snapshot


@dataclass(frozen=True, slots=True)
class Growth:
    """Named bytes directly inside a currently visible folder at two saved observations."""

    folder: Node
    before: int
    after: int
    candidates: tuple[Node, ...]

    @property
    def change(self) -> int:
        """Signed growth. Other descendants are accounted separately."""
        return self.after - self.before


@dataclass(frozen=True, slots=True)
class GrowthReport:
    """Whole-root change can include paths that no longer have a visible current folder."""

    start: float
    end: float
    difference: int
    rows: list[Growth]


def _direct(scan: SavedScan, cancel: threading.Event) -> dict[str, int]:
    """Subtract immediate subtrees once without summing overlapping folder totals."""
    sizes = {key: folder.size for key, folder in scan.folders.items()}
    for index, (key, folder) in enumerate(scan.folders.items()):
        if index % PACE_EVERY == 0:
            give_way()
            if cancel.is_set():
                raise HistoryCancelledError
        if key:
            parent = key.rpartition("/")[0]
            if parent not in sizes or folder.size > sizes[parent]:
                raise ValueError("Invalid saved folder totals")
            sizes[parent] -= folder.size
    return sizes


def _visible(root: Node, policy: CleanupPolicy, cancel: threading.Event):
    """Emit paths only from the current tree. No saved path is opened or used as a target."""
    stack = [(root, "")]
    while stack:
        give_way()
        if cancel.is_set():
            raise HistoryCancelledError
        folder, key = stack.pop()
        if folder.is_link or folder.error or policy.excludes(folder):
            continue
        yield folder, key
        prefix = key + "/" if key else ""
        for i, child in enumerate(folder.children):
            if i % PACE_EVERY == 0 and cancel.is_set():
                raise HistoryCancelledError
            if child.is_dir:
                stack.append((child, prefix + folder_key(child.name)))


def _targets(folder: Node, direct: dict[Node, list[Node]], candidates: set[Node]) -> tuple[Node, ...]:
    node: Node | None = folder
    while node is not None:
        if node in candidates:
            return (node,)
        node = node.parent
    return tuple(direct.get(folder, ()))


def _changes(root, policy, candidates, first, last, cancel):
    direct: dict[Node, list[Node]] = {}
    for node in candidates:
        if cancel.is_set():
            raise HistoryCancelledError
        if not node.is_dir and node.parent is not None:
            direct.setdefault(node.parent, []).append(node)
    before = _direct(load_history(first, cancel=cancel), cancel)
    after = _direct(load_history(last, cancel=cancel), cancel)
    rows = []
    for folder, key in _visible(root, policy, cancel):
        a, b = before.get(key, 0), after.get(key, 0)
        if a != b:
            rows.append(Growth(folder, a, b, _targets(folder, direct, candidates)))
    return GrowthReport(first.sort_key()[0].timestamp(), last.sort_key()[0].timestamp(), last.size - first.size, rows)


def recent_growth(root: Node, policy: CleanupPolicy, candidates: set[Node], history: ScanHistory | None,
                  cancel: threading.Event, *, now: datetime | None = None,
                  start: datetime | None = None) -> GrowthReport | None:
    """Require two comparable complete observations of the same source in the chosen period."""
    if history is None or root.path is None or not root.snapshot or cancel.is_set():
        return None
    # The period ends just after now: a scan saved at this very instant (a coarse clock gives the next save
    # and this question the same one) is the latest observation, not one past the end.
    end = now or datetime.now(UTC) + timedelta(microseconds=1)
    try:
        pair = history.endpoints((root.path,), start=start or end - timedelta(days=1), end=end,
                                 cancel=cancel).get(root.path)
        if not pair:
            return None
        first, last = pair
        measure = first.measurement
        if (first.incomplete or last.incomplete or first.saved == last.saved or not measure
                or measure != last.measurement
                or (measure.device, measure.inode) != unpack_snapshot(root.snapshot).identity):
            return None
        return _changes(root, policy, candidates, first, last, cancel)
    except (HistoryCancelledError, OSError, UnicodeError, ValueError, RecursionError):
        return None


def _nearest_owner(node: Node | None, resolved: dict[Node, str | None]) -> str | None:
    """Cache shared ancestors without changing the scan tree."""
    path = []
    while node is not None and node not in resolved:
        path.append(node)
        node = node.parent
    owner = resolved.get(node) if node is not None else None
    for ancestor in path:
        resolved[ancestor] = owner
    return owner


def growth_by_app(apps, report: GrowthReport | None, cancel: threading.Event) -> dict[str, list[Growth]]:
    """Partition signed rows by nearest unambiguous live owner. Keep known zero totals separate from unknown."""
    if not report:
        return {}
    owners: dict[Node, str] = {}
    file_owners: dict[Node, set[str]] = {}
    groups: dict[str, list[Growth]] = {}
    unknown: set[str] = set()
    for app in apps:
        for part in app.parts:
            if cancel.is_set():
                return {}
            if part.node.is_dir:
                previous = owners.setdefault(part.node, app.app)
                if previous != app.app:
                    unknown.update((previous, app.app))
                groups.setdefault(app.app, [])
            else:
                file_owners.setdefault(part.node.parent, set()).add(app.app)
    resolved: dict[Node, str | None] = dict(owners)
    for row in report.rows:
        if cancel.is_set():
            return {}
        owner = _nearest_owner(row.folder, resolved)
        # Saved scans cannot separate individual disk images from neighboring files.
        if row.folder in file_owners:
            unknown.update(file_owners[row.folder])
            if owner is not None:
                unknown.add(owner)
        elif owner is not None:
            groups[owner].append(row)
    return {name: rows for name, rows in groups.items() if name not in unknown}


def application_changes(apps, report: GrowthReport | None, cancel: threading.Event) -> dict[str, int]:
    """Sum the same signed rows that appear in the application drilldown."""
    return {name: sum(row.change for row in rows) for name, rows in growth_by_app(apps, report, cancel).items()}
