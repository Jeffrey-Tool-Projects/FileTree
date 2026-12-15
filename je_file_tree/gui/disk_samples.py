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
    return [row for row in parsed[-_LIMIT:] if isinstance(row, list) and len(row) == _FIELDS
            and type(row[0]) is int and 0 < row[0] <= 2**40 and row[1] in _HEALTH
            and all(n is None or type(n) is int and 0 <= n < 2**64 for n in row[2:])]


def record(settings: QSettings, disk: PhysicalDisk) -> None:
    """At most one snapshot per minute. A replacement or reset may reduce a counter."""
    if not disk.identifier or not disk.size:
        return
    previous = samples(settings, disk)
    now = int(time.time())
    if previous and previous[-1][0] // 60 == now // 60:
        previous.pop()
    previous.append([now, disk.health, disk.temperature, disk.wear, disk.power_on_hours, disk.write_bytes])
    settings.setValue(_key(disk), json.dumps(previous[-_LIMIT:]))


class HealthHistory(QTableWidget):
    """A read-only list of raw samples. Never infer lifetime writes or assume a zero for missing sensors."""

    def __init__(self, parent):
        super().__init__(0, _FIELDS, parent)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setAccessibleName(tr("trend_history"))
        self.setHorizontalHeaderLabels([tr(key) for key in ("trend_time", "disks_col_health", "trend_temperature",
                                                             "trend_wear", "trend_hours", "trend_writes")])
        self.setToolTip(tr("trend_hint"))
        self.hide()

    def load(self, settings: QSettings | None, disk: PhysicalDisk | None, unit: str) -> None:
        """Keep the current machine's history separate from portable scan results."""
        rows = samples(settings, disk) if settings is not None and disk is not None else []
        self.setRowCount(len(rows))
        for row, (stamp, health, temp, wear, hours, written) in enumerate(reversed(rows)):
            values = [format_time(stamp), tr("disks_state_" + health), temp, wear, hours,
                      None if written is None else format_size(written, unit)]
            for column, value in enumerate(values):
                item = QTableWidgetItem(tr("disks_not_reported") if value is None else str(value))
                item.setTextAlignment(Qt.AlignCenter)
                self.setItem(row, column, item)
        self.resizeColumnsToContents()
