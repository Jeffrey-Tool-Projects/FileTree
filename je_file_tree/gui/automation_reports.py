"""Latest opt-in per-root summaries. Stored values are bounded, never used as operation targets."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import html
import json
import os
from pathlib import Path
import stat

from PySide6.QtCore import QObject, QSettings, QStandardPaths, QThread

from je_file_tree.core.background import MonitorConfig
from je_file_tree.core.export import _atomic_file, export_table_csv
from je_file_tree.core.formatting import format_change, format_count, format_size
from je_file_tree.gui.i18n import tr

_MAX_DATE = 64
_MAX_SUMMARY = 1024
_GROUP = "automation_reports_v1"


def _key(root: str, plan: str = "") -> str:
    path = os.path.normcase(os.path.normpath(root))
    if plan:
        path = f"{plan}\0{path}"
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

    def save(self, settings: QSettings, root: str, plan: str = "") -> None:
        """Replace only the slot associated with the completed root."""
        settings.setValue(f"{_GROUP}/{_key(root, plan)}", json.dumps(asdict(self)))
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
    keys = {_key(path, plan.name) for plan in config.plans if plan.automation.reports for path in plan.roots}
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
    for plan in config.plans:
        if not plan.automation.reports:
            continue
        for root in plan.roots:
            label = f"{plan.name} · {root}" if plan.name else root
            text = settings.value(f"{_GROUP}/{_key(root, plan.name)}")
            if text is None:
                continue
            try:
                if not isinstance(text, str) or len(text) > _MAX_SUMMARY:
                    raise ValueError("Invalid report metadata")
                report = Summary(**json.loads(text))
                rows.append(report.cells(label, unit))
            except (ValueError, TypeError, RecursionError, OSError, OverflowError):
                rows.append(("—", label, tr("trend_unknown"), "—", "—", "—", "—"))
    return rows


def export_folder(settings: QSettings) -> Path | None:
    """Files stay in the application data area or beside a portable INI file."""
    if settings.format() == QSettings.Format.IniFormat:
        return Path(settings.fileName()).parent / "FileTree-reports"
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base) / "FileTree-reports" if base else None


class ReportWriter(QThread):
    """Replace a single bounded pair of opt-in summaries per schedule and root with escaped text."""

    def __init__(self, folder: Path, name: str, root: str, summary: Summary, parent: QObject,
                 *, template: str = "full") -> None:
        super().__init__(parent)
        self.folder, self.error = folder, ""
        self.stem = "scan-" + _key(root, name)
        keys = (
            "auto_name", "history_time", "column_path", "automation_coverage", "history_logical",
            "trend_change", "automation_count", "automation_bytes")
        values = (name or tr("auto_default"), *summary.cells(root, "B"))
        excluded = {"full": (), "growth": ("automation_count", "automation_bytes"),
                    "cleanup": ("history_logical", "trend_change")}[template]
        selected = [(tr(key), cell) for key, cell in zip(keys, values, strict=True) if key not in excluded]
        self.columns, self.row = zip(*selected, strict=True)

    def run(self) -> None:
        """Never interpret source paths or names as report destinations."""
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = self.folder.lstat()
            if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise OSError("Report destination must be a regular directory")
            if self.isInterruptionRequested():
                return
            export_table_csv(self.columns, [self.row], self.folder / (self.stem + ".csv"))
            if self.isInterruptionRequested():
                return
            with _atomic_file(self.folder / (self.stem + ".html"), encoding="utf-8") as stream:
                stream.write('<!doctype html><meta charset="utf-8"><title>FileTree</title>'
                             '<style>body{font:1rem system-ui;margin:3rem;max-width:70em}'
                             'th,td{padding:.6rem;text-align:left;border-bottom:1px solid #ccc;'
                             'overflow-wrap:anywhere}table{border-collapse:collapse}</style>'
                             '<h1>FileTree</h1><table>')
                for label, cell in zip(self.columns, self.row, strict=True):
                    stream.write(f'<tr><th scope="row">{html.escape(label)}</th><td>{html.escape(cell)}</td></tr>')
                stream.write("</table>")
        except (OSError, ValueError) as error:
            self.error = str(error)
