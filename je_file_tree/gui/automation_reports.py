"""Latest opt-in per-root summaries. Stored values are bounded, never used as operation targets."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import json
import os

from PySide6.QtCore import QSettings

from je_file_tree.core.background import MonitorConfig
from je_file_tree.core.formatting import format_change, format_count, format_size
from je_file_tree.gui.i18n import tr

_MAX_DATE = 64
_MAX_SUMMARY = 1024
_GROUP = "automation_reports_v1"


def _key(root: str) -> str:
    path = os.path.normcase(os.path.normpath(root))
    return hashlib.sha256(path.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True, slots=True)
class Summary:
    """A saved scan's logical size, change and candidate totals. No list of filenames is retained."""

    saved: str
    size: int
    change: int | None
    incomplete: bool
    count: int | None
    candidate_bytes: int | None

    def __post_init__(self) -> None:
        values = (self.size, self.count, self.candidate_bytes)
        if (not isinstance(self.saved, str) or len(self.saved) > _MAX_DATE
                or datetime.fromisoformat(self.saved).tzinfo is None
                or type(self.size) is not int or type(self.incomplete) is not bool
                or any(v is not None and (type(v) is not int or not 0 <= v < 2**96) for v in values)
                or (self.change is not None and (type(self.change) is not int or abs(self.change) >= 2**96))):
            raise ValueError("Invalid scheduled report")

    def save(self, settings: QSettings, root: str) -> None:
        """Replace only the slot associated with the completed root."""
        settings.setValue(f"{_GROUP}/{_key(root)}", json.dumps(asdict(self)))
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            raise OSError("Could not store the scheduled report")

    def cells(self, root: str, unit: str) -> tuple[str, ...]:
        """Keep unknown and partial values separate from measured zero."""
        unknown = tr("trend_unknown")
        return (datetime.fromisoformat(self.saved).astimezone().strftime("%Y-%m-%d %H:%M"), root,
                tr("automation_partial" if self.incomplete else "automation_complete"),
                format_size(self.size, unit), format_change(self.change, unit) if self.change is not None else unknown,
                format_count(self.count) if self.count is not None else unknown,
                format_size(self.candidate_bytes, unit) if self.candidate_bytes is not None else unknown)


def retain(settings: QSettings, config: MonitorConfig) -> None:
    """Opting out of reports or removing roots drops the corresponding summaries."""
    keys = {_key(path) for path in config.roots} if config.automation.reports else set()
    settings.beginGroup(_GROUP)
    try:
        for key in settings.childKeys():
            if key not in keys:
                settings.remove(key)
    finally:
        settings.endGroup()


def read_reports(settings: QSettings, config: MonitorConfig, unit: str) -> list[tuple[str, ...]]:
    """Display only current roots. Never infer a path from persisted report data."""
    rows = []
    if config.automation.reports:
        for root in config.roots:
            text = settings.value(f"{_GROUP}/{_key(root)}")
            if text is None:
                continue
            try:
                if not isinstance(text, str) or len(text) > _MAX_SUMMARY:
                    raise ValueError("Invalid report metadata")
                report = Summary(**json.loads(text))
                rows.append(report.cells(root, unit))
            except (ValueError, TypeError, RecursionError, OSError, OverflowError):
                rows.append(("—", root, tr("trend_unknown"), "—", "—", "—", "—"))
    return rows
