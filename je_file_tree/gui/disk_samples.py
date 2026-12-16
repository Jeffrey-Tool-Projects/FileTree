"""Optional local physical-disk snapshots, grouped by OS address, model and size, without serial numbers."""

from __future__ import annotations

import hashlib
import json
import time

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem

from je_file_tree.core.disks import PhysicalDisk
from je_file_tree.core.formatting import format_size, format_time
from je_file_tree.gui.i18n import tr

_LIMIT = 90
_MAX_LENGTH = 16384
_FIELDS = 6
_HEALTH = ("healthy", "warning", "unhealthy", "unknown")


def _key(disk: PhysicalDisk) -> str:
    identity = (disk.identifier, disk.model, disk.size, disk.bus)
    return "disk_samples/" + hashlib.sha256(repr(identity).encode()).hexdigest()


def samples(settings: QSettings, disk: PhysicalDisk) -> list:
    """Treat malformed saved values as unavailable."""
    raw = settings.value(_key(disk), "[]")
    if not isinstance(raw, str) or len(raw) > _MAX_LENGTH:
        return []
    try:
        parsed = json.loads(raw)
    except (ValueError, RecursionError):
        return []
    if not isinstance(parsed, list):
        return []
    readings = {}
    for row in parsed[-_LIMIT:]:
        if not isinstance(row, list) or len(row) != _FIELDS:
            continue
        stamp, health, temp, wear, hours, written = row
        if type(stamp) is not int or not 0 < stamp <= 2**40 or health not in _HEALTH:
            continue
        readings[stamp // 60] = [stamp, health, _reading(temp, 254, minimum=1), _reading(wear, 100),
                                 _reading(hours), _reading(written)]
    return [readings[minute] for minute in sorted(readings)]


def _reading(value, maximum: int = 2**64 - 1, *, minimum: int = 0) -> int | None:
    return value if type(value) is int and minimum <= value <= maximum else None


def _write_change(current: list, prior: list | None, unit: str) -> str | None:
    if prior is None:
        return None
    _, _, _, wear, hours, written = current
    _, _, _, old_wear, old_hours, old_written = prior
    if old_written is None or written is None:
        return None
    counters = ((old_wear, wear), (old_hours, hours), (old_written, written))
    if any(old is not None and new is not None and new < old for old, new in counters):
        return tr("trend_counter_reset")
    return format_size(written - old_written, unit)


def record(settings: QSettings, disk: PhysicalDisk) -> None:
    """At most one snapshot per minute. A replacement or reset may reduce a counter."""
    if not disk.identifier or not disk.size:
        return
    now = int(time.time())
    previous = [row for row in samples(settings, disk) if row[0] // 60 < now // 60]
    previous.append([now, disk.health, disk.temperature, disk.wear, disk.power_on_hours, disk.write_bytes])
    settings.setValue(_key(disk), json.dumps(previous[-_LIMIT:]))


class HealthHistory(QTableWidget):
    """A read-only list of raw samples. Never infer lifetime writes or assume a zero for missing sensors."""

    def __init__(self, parent):
        super().__init__(0, _FIELDS + 1, parent)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.retranslate()
        self.hide()

    def retranslate(self) -> None:
        """Keep the history headings in sync with the current language."""
        self.setAccessibleName(tr("trend_history"))
        self.setHorizontalHeaderLabels([tr(key) for key in ("trend_time", "disks_col_health", "trend_temperature",
                                                             "trend_wear", "trend_hours", "trend_writes",
                                                             "trend_write_delta")])
        self.setToolTip(tr("trend_hint"))

    def load(self, settings: QSettings | None, disk: PhysicalDisk | None, unit: str) -> None:
        """Keep the current machine's history separate from portable scan results."""
        rows = samples(settings, disk) if settings is not None and disk is not None else []
        self.setRowCount(len(rows))
        for row, index in enumerate(reversed(range(len(rows)))):
            stamp, health, temp, wear, hours, written = rows[index]
            delta = _write_change(rows[index], rows[index - 1] if index else None, unit)
            values = [format_time(stamp), tr("disks_state_" + health), temp, wear, hours,
                      None if written is None else format_size(written, unit), delta]
            for column, value in enumerate(values):
                item = QTableWidgetItem(tr("disks_not_reported") if value is None else str(value))
                item.setTextAlignment(Qt.AlignCenter)
                self.setItem(row, column, item)
        self.resizeColumnsToContents()
