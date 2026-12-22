"""Personalized home sections and background comparisons of saved folder totals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import os
import threading

from PySide6.QtCore import QDate, QSettings, Qt, Signal, QThread
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout, QWidget,
)

from je_file_tree.core.formatting import AUTO_UNIT, format_change, format_size
from je_file_tree.core.history import HistoryCancelledError, HistoryEntry, ScanHistory
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.history import configured_history
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.icon_tile import IconTile
from je_file_tree.gui.locale_font import emphasise
from je_file_tree.gui.layout_profiles import HOME as SECTIONS
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import after_threads


LAYOUT_KEY = "home_sections"
Layout = tuple[tuple[str, bool], ...]
_DEFAULT = tuple((key, True) for key in SECTIONS)
_DAY = 86400


def local_period(end: QDate, days: int, custom_start: QDate | None = None) -> tuple[datetime, datetime]:
    """Include the final local calendar day, even across a daylight saving transition."""
    start = end.addDays(1 - days) if days else custom_start
    if start is None or start > end:
        raise ValueError("Invalid calendar range")
    return (datetime.combine(start.toPython(), datetime.min.time()).astimezone(),
            datetime.combine(end.toPython() + timedelta(days=1), datetime.min.time()).astimezone())


def read_layout(settings: QSettings | None) -> Layout:
    """Restore only distinct, known sections and leave new sections visible."""
    if settings is None:
        return _DEFAULT
    try:
        rows = json.loads(settings.value(LAYOUT_KEY, "[]"))
        if not isinstance(rows, list) or len(rows) > len(SECTIONS):
            return _DEFAULT
        layout = {}
        for key, visible in rows:
            if key not in SECTIONS or key in layout or type(visible) is not bool:
                return _DEFAULT
            layout[key] = visible
    except (TypeError, ValueError, RecursionError):
        return _DEFAULT
    return (*layout.items(), *((key, True) for key in SECTIONS if key not in layout))


class HomeLayoutDialog(QDialog):
    """Changing a row or check mark takes effect only after accepting the dialog."""

    def __init__(self, sections: Layout, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle(tr("dash_layout"))
        self.rows = QListWidget()
        self.rows.setAccessibleName(self.windowTitle())
        self._fill(sections)
        self.up = QPushButton("↑ " + tr("dash_up"))
        self.down = QPushButton("↓ " + tr("dash_down"))
        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        self.rows.currentRowChanged.connect(self._selection)
        self._selection(0)
        actions = QHBoxLayout()
        actions.addWidget(self.up)
        actions.addWidget(self.down)
        standard = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(standard.Ok | standard.Cancel | standard.RestoreDefaults)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(standard.RestoreDefaults).clicked.connect(lambda: self._fill(_DEFAULT))
        layout = QVBoxLayout(self)
        hint = QLabel(tr("dash_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self.rows)
        layout.addLayout(actions)
        layout.addWidget(buttons)
        fit_window(self, 440, 380)

    def _selection(self, row: int) -> None:
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.rows.count() - 1)

    def _fill(self, sections: Layout) -> None:
        self.rows.clear()
        for key, visible in sections:
            item = QListWidgetItem(tr(key), self.rows)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
        self.rows.setCurrentRow(0)

    def _move(self, step: int) -> None:
        index = self.rows.currentRow()
        item = self.rows.takeItem(index)
        self.rows.insertItem(index + step, item)
        self.rows.setCurrentRow(index + step)

    def choices(self) -> Layout:
        """Capture stable section keys, independent of the language shown."""
        rows = (self.rows.item(i) for i in range(self.rows.count()))
        return tuple((row.data(Qt.ItemDataRole.UserRole), row.checkState() == Qt.CheckState.Checked) for row in rows)


@dataclass(frozen=True, slots=True)
class Growth:
    root: str
    first: datetime
    last: datetime
    size: int
    change: int

    @property
    def daily(self) -> float:
        return self.change * _DAY / (self.last - self.first).total_seconds()


def growth_rows(endpoints: dict[str, tuple[HistoryEntry, HistoryEntry]]) -> tuple[Growth, ...]:
    """Compare only complete snapshots of the same identity taken with the same inclusion rules."""
    rows = []
    for root, (first, last) in endpoints.items():
        start, end = datetime.fromisoformat(first.saved), datetime.fromisoformat(last.saved)
        if (first.incomplete or last.incomplete or start >= end
                or first.measurement is None or first.measurement != last.measurement):
            continue
        rows.append(Growth(root, start, end, last.size, last.size - first.size))
    return tuple(sorted(rows, key=lambda row: -row.daily))


class GrowthWorker(QThread):
    ready = Signal(object)
    failed = Signal()

    def __init__(self, store: ScanHistory, roots: tuple[str, ...], start: datetime, end: datetime, parent: QWidget):
        super().__init__(parent)
        self.store, self.roots, self.start_at, self.end_at = store, roots, start, end
        self.cancel = threading.Event()

    def run(self) -> None:
        try:
            rows = self.store.endpoints(self.roots, start=self.start_at, end=self.end_at, cancel=self.cancel)
            self.ready.emit(growth_rows(rows))
        except HistoryCancelledError:
            return
        except (OSError, ValueError, OverflowError):
            self.failed.emit()


class GrowthPanel(QWidget):
    """Read history only for a visible dashboard. Never start a scan without an explicit click."""

    scan_requested = Signal(str)

    def __init__(self, settings: QSettings | None):
        super().__init__()
        self.settings = settings
        self.roots: tuple[str, ...] = ()
        self.unit = AUTO_UNIT
        self.worker: GrowthWorker | None = None
        self._pending = self._closed = False
        self.rows: tuple[Growth, ...] = ()
        self._message = "dash_empty"
        self.heading = QLabel()
        emphasise(self.heading)
        self.period = QComboBox()
        for days in (7, 30, 0):
            self.period.addItem("", days)
        today = QDate.currentDate()
        self.start_date, self.end_date = QDateEdit(today.addDays(-6)), QDateEdit(today)
        self.custom = QWidget()
        self._dates = custom = QHBoxLayout(self.custom)
        custom.setContentsMargins(0, 0, 0, 0)
        for field in (self.start_date, self.end_date):
            field.setCalendarPopup(True)
            field.setDisplayFormat("yyyy-MM-dd")
            field.setMaximumDate(today)
            field.dateChanged.connect(self.refresh)
            custom.addWidget(field)
        self.custom.hide()
        self.period.currentIndexChanged.connect(self.refresh)
        self.message = QLabel()
        self.message.setProperty("role", "caption")
        self.message.setWordWrap(True)
        self.grid = QGridLayout()
        self._columns = 2
        self._header = heading = QHBoxLayout()
        heading.addWidget(self.heading, 1)
        self.heading.setWordWrap(True)
        heading.addWidget(self.period)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(heading)
        column.addWidget(self.custom)
        column.addWidget(self.message)
        column.addLayout(self.grid)

    def fit(self, width: int) -> None:
        direction = QHBoxLayout.Direction
        dates = self.start_date.sizeHint().width() + self.end_date.sizeHint().width() + self._dates.spacing()
        self._dates.setDirection(direction.TopToBottom if dates > width else direction.LeftToRight)
        header = self.period.sizeHint().width() + text_scaled(220)
        self._header.setDirection(direction.TopToBottom if header > width else direction.LeftToRight)
        self._columns = 1 if width < text_scaled(500) else 2
        reflow_grid(self.grid, self._columns, 2)

    def retranslate(self, unit: str) -> None:
        self.unit = unit
        self.heading.setText(tr("dash_growth"))
        self.period.setAccessibleName(tr("trend_period"))
        for index, key in enumerate(("dash_week", "trend_period_30", "trend_period_custom")):
            self.period.setItemText(index, tr(key))
        self.start_date.setAccessibleName(tr("search_date_start"))
        self.end_date.setAccessibleName(tr("search_date_through"))
        self._render()

    def _render(self) -> None:
        self.message.setText(tr(self._message))
        self.message.setVisible(not self.rows)
        while self.grid.count() > len(self.rows):
            tile = self.grid.takeAt(self.grid.count() - 1).widget()
            tile.hide()
            tile.deleteLater()
        for index, row in enumerate(self.rows):
            if index == self.grid.count():
                tile = IconTile("chart", semantic.REVIEW, "")
                tile.clicked.connect(lambda _checked=False, card=tile: self.scan_requested.emit(card.property("root")))
                self.grid.addWidget(tile, index // self._columns, index % self._columns)
            tile = self.grid.itemAt(index).widget()
            tile.setProperty("root", row.root)
            title = os.path.basename(os.path.normpath(row.root)) or row.root
            rate = tr("dash_rate", change=format_change(row.change, self.unit),
                      daily=format_change(round(row.daily), self.unit))
            dates = tr("dash_period", first=row.first.astimezone().strftime("%Y-%m-%d %H:%M"),
                       last=row.last.astimezone().strftime("%Y-%m-%d %H:%M"), size=format_size(row.size, self.unit))
            tile.set_texts(title, rate)
            tile.setAccessibleName(tr("welcome_drive_tip", path=row.root))
            tile.setAccessibleDescription(f"{rate} · {dates}")
            tile.setToolTip(f"{tile.accessibleName()}\n{rate}\n{dates}")

    def refresh(self) -> None:
        days = self.period.currentData()
        self.custom.setVisible(not days)
        if self.worker is not None:
            self.worker.cancel.set()
            self._pending = True
            return
        if self._closed or not self.isVisible():
            return
        today = QDate.currentDate()
        start = today.addDays(1 - days) if days else self.start_date.date()
        end = today if days else self.end_date.date()
        store = configured_history(self.settings) if self.settings is not None else None
        if start > end:
            self._show((), "trend_date_order")
        elif store is None:
            self._show((), "dash_disabled")
        elif not self.roots:
            self._show((), "dash_empty")
        else:
            try:
                since, until = local_period(end, days, start)
            except (ValueError, OverflowError, OSError) as error:
                # Windows cannot convert dates before the local timestamp range.
                self._show((), "dash_unavailable")
                self.message.setText(tr("trend_invalid", reason=str(error)))
                return
            self._show((), "dash_loading")
            worker = GrowthWorker(store, self.roots, since, until, self)
            self.worker = worker
            worker.ready.connect(lambda rows: self._show(rows, "dash_empty"))
            worker.failed.connect(lambda: self._show((), "dash_unavailable"))
            worker.finished.connect(lambda: after_threads((worker,), lambda: self._finished(worker), self))
            worker.start()

    def _show(self, rows: tuple[Growth, ...], message: str) -> None:
        if not self._closed and (self.worker is None or not self.worker.cancel.is_set()):
            self.rows, self._message = rows, message
            self._render()

    def _finished(self, worker: GrowthWorker) -> None:
        self.worker = None
        worker.deleteLater()
        if self._pending and not self._closed:
            self._pending = False
            self.refresh()

    def shutdown(self, *, wait: bool) -> None:
        self._closed = True
        if self.worker is not None:
            self.worker.cancel.set()
            if wait:
                wait_for(self.worker)


def reflow_grid(grid: QGridLayout, columns: int, maximum: int) -> None:
    for column in range(maximum):
        grid.setColumnStretch(column, int(column < columns))
    if all(grid.getItemPosition(i)[:2] == divmod(i, columns) for i in range(grid.count())):
        return
    # Reuse each layout item. Re-adding managed widgets caused native crashes on subsequent Qt allocations.
    items = [grid.takeAt(0) for _ in range(grid.count())]
    for index, item in enumerate(items):
        grid.addItem(item, index // columns, index % columns)
