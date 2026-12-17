"""Read-only mounted-volume capacity and Trash overview on an owned cancellable worker."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
import threading
import time
from typing import Any

from PySide6.QtCore import QSettings, QSortFilterProxyModel, QStorageInfo, QThread, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialogButtonBox, QLabel, QPushButton,
                              QSpinBox, QStyledItemDelegate, QStyle, QStyleOptionProgressBar, QTableView, QWidget)

from je_file_tree.core.allocation import allocation_unit
from je_file_tree.core.background import MAX_THRESHOLD
from je_file_tree.core.forecast import Forecast, ForecastStore, Sample, forecast, recent_series
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.trash_size import TrashUsage, trash_usage
from je_file_tree.gui import forecast as forecast_view
from je_file_tree.gui.background_settings import configuration, save_reserve, volume_reserve, volume_token
from je_file_tree.gui.dialog_cards import DialogCards, DialogRow, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import WorkerDialog, queue_worker, retire_worker
from je_file_tree.gui.tables import SORT_ROLE, Column, _TableModel
from je_file_tree.gui.window_fit import fit_window

_LIMIT = 256
_FREE_COLUMN = 5
_FORECAST_COLUMN = 9
_RESERVE_COLUMN = 10


def _sort_amount(amount: int | None) -> int:
    return -1 if amount is None else amount


@dataclass(frozen=True, slots=True)
class Volume:
    """Copied scalar storage values; POSIX transfer block sizes are not cluster allocation sizes."""

    root: str
    name: str
    filesystem: str
    total: int
    used: int | None
    available: int | None
    cluster: int | None
    trash: TrashUsage
    forecast: Forecast | None = None
    trend: tuple[float, ...] = ()
    volume_id: str = ""
    reserve: int | None = None


class VolumesModel(_TableModel[Volume]):
    """Mounted root, filesystem, OS capacity, available space bar, cluster, Trash totals and forecast."""

    recording = True

    def _size(self, value: int | None) -> str:
        return tr("size_unknown") if value is None else format_size(value, self.unit)

    def build_columns(self) -> Sequence[Column[Volume]]:
        """Keep numeric sorting independent of translated units and unavailable metadata."""
        return (Column("volume_root", lambda row: row.root, lambda row: row.root),
                Column("volume_name", lambda row: row.name, lambda row: row.name.casefold()),
                Column("volume_fs", lambda row: row.filesystem, lambda row: row.filesystem),
                Column("volume_total", lambda row: self._size(row.total), lambda row: row.total, numeric=True),
                Column("volume_used", lambda row: self._size(row.used), lambda row: _sort_amount(row.used),
                       numeric=True),
                Column("volume_free", lambda row: self._size(row.available), lambda row: _sort_amount(row.available),
                       numeric=True),
                Column("volume_cluster", lambda row: self._size(row.cluster), lambda row: row.cluster or -1,
                       numeric=True),
                Column("volume_trash", self._trash_size, lambda row: row.trash.size, numeric=True),
                Column("volume_trash_count", lambda row: format_count(row.trash.count) if row.trash.complete
                       else tr("volume_trash_partial", known=format_count(row.trash.count)),
                       lambda row: row.trash.count, numeric=True),
                Column("forecast_column",
                       lambda row: forecast_view.forecast_text(row.forecast, self.unit, recording=self.recording),
                       lambda row: forecast_view.sort_value(row.forecast)),
                Column("volume_reserve", lambda row: f"{row.reserve}%" if row.reserve else tr("volume_inherit"),
                       lambda row: row.reserve or 0, numeric=True))

    def _trash_size(self, row: Volume) -> str:
        size = self._size(row.trash.size)
        return size if row.trash.complete else tr("volume_trash_partial", known=size)

    def extra_data(self, row: Volume, role: int) -> Any:
        """Expose scalar volume information for activation, free-space bars and error tooltips."""
        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == forecast_view.TREND_ROLE:
            return row.trend
        if role == Qt.ItemDataRole.ToolTipRole:
            return row.trash.error or tr("volume_hint")
        return None

    def data(self, index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt: the forecast column explains its estimate in its own tooltip."""
        if role == Qt.ItemDataRole.ToolTipRole and index.isValid() and index.column() == _FORECAST_COLUMN:
            row = self.row_at(index.row())
            return None if row is None else forecast_view.forecast_tooltip(
                row.forecast, recording=self.recording, unit=self.unit)
        return super().data(index, role)


class FreeSpaceDelegate(QStyledItemDelegate):
    """Paint an available-space bar with the native palette and the capacity text."""

    def paint(self, painter, option, index) -> None:
        """Qt: show available share for the corresponding copied volume row."""
        row = index.data(Qt.ItemDataRole.UserRole)
        if not isinstance(row, Volume) or row.total <= 0 or row.available is None:
            super().paint(painter, option, index)
            return
        bar = QStyleOptionProgressBar()
        bar.rect = option.rect.adjusted(2, 2, -2, -2)
        bar.palette = option.palette
        bar.state = option.state | QStyle.StateFlag.State_Horizontal
        bar.direction = option.direction
        bar.minimum, bar.maximum = 0, 1000
        bar.progress = max(0, min(1000, round(1000 * row.available / row.total)))
        bar.text = f"{index.data()} ({round(100 * row.available / row.total)}%)"
        bar.textVisible = True
        bar.textAlignment = Qt.AlignmentFlag.AlignCenter
        QApplication.style().drawControl(QStyle.ControlElement.CE_ProgressBar, bar, painter)


def _identity(storage: QStorageInfo, root: str, filesystem: str) -> str:
    """Mounted root, OS device and filesystem: another disk mounted at the same root starts a new history."""
    device = bytes(storage.device()).decode("utf-8", "replace")
    return "\x1f".join((root, device, filesystem))


def _observed(row: Volume) -> bool:
    return row.used is not None and 0 <= row.used <= row.total


class VolumesWorker(QThread):
    """Construct/refresh Qt storage values, query Trash and record/forecast used space outside the GUI thread."""

    ready = Signal(object, int, object)

    def __init__(self, parent: QWidget, store: ForecastStore | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()
        self.store = store
        self.clock = clock

    def run(self) -> None:
        """Emit a bounded completed overview; Stop suppresses partial/late results."""
        rows, identities, count = [], [], 0
        for storage in QStorageInfo.mountedVolumes():
            if self.cancel.is_set():
                return
            storage.refresh()
            if not storage.isValid() or not storage.isReady() or storage.bytesTotal() <= 0:
                continue
            count += 1
            if len(rows) >= _LIMIT:
                continue
            root = storage.rootPath()
            trash = trash_usage(root, cancel=self.cancel)
            if trash is None:
                return
            filesystem = bytes(storage.fileSystemType()).decode("utf-8", "replace")
            rows.append(Volume(root, storage.displayName(), filesystem,
                               storage.bytesTotal(), storage.bytesTotal() - storage.bytesFree()
                               if storage.bytesFree() >= 0 else None,
                               storage.bytesAvailable() if storage.bytesAvailable() >= 0 else None,
                               allocation_unit(root),
                               trash, volume_id=volume_token(storage)))
            identities.append(_identity(storage, root, filesystem))
        if self.cancel.is_set():
            return
        rows, notice = self._forecast(rows, identities)
        if not self.cancel.is_set():
            self.ready.emit(rows, count, notice)

    def _forecast(self, rows: list[Volume], identities: list[str]) -> tuple[list[Volume], tuple[str, dict] | None]:
        """Record one sample per readable volume (at most one every few hours) and forecast each from its history."""
        if self.store is None:
            return rows, None
        now = self.clock()
        outcome = self.store.record((key, Sample(now, row.used, row.total))
                                    for row, key in zip(rows, identities, strict=True) if _observed(row))
        notice = (("forecast_newer", {}) if outcome.newer else
                  ("forecast_save_failed", {"reason": outcome.error}) if outcome.error else None)
        result = []
        for row, key in zip(rows, identities, strict=True):
            if not _observed(row):
                result.append(row)
                continue
            # Throttle writes, never the live reading. Identical timestamps count only once.
            samples = (*outcome.volumes.get(key, ()), Sample(now, row.used, row.total))
            trend = tuple(sample.used / sample.total for sample in recent_series(samples, now))
            result.append(replace(row, forecast=forecast(samples, now), trend=trend))
        return result, notice


class VolumesDialog(WorkerDialog):
    """Choose a mounted root to scan without changing any filesystem entry."""

    scan_requested = Signal(str)
    reserve_changed = Signal()
    records_forecast = True
    """False in subclasses that reuse the survey for another purpose: no recording, no forecast column."""

    def __init__(self, unit: str, parent: QWidget | None = None, *, settings: QSettings | None = None,
                 store: ForecastStore | None = None, clock: Callable[[], float] = time.time) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_volumes"))
        fit_window(self, 1560, 540)
        self._closed = False
        self.settings = settings if settings is not None else QSettings()
        self._store = store
        self._clock = clock
        self._notice: tuple[str, dict] | None = None
        self._build_table(unit)
        self.hint = QLabel(tr("volume_hint"))
        self.hint.setWordWrap(True)
        self.status = QLabel(tr("volume_reading"))
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.record = QCheckBox(tr("forecast_record"))
        self.record.setToolTip(forecast_view.record_tip())
        self.record.setChecked(forecast_view.recording_enabled(self.settings))
        self.record.toggled.connect(self._set_recording)
        self.stop_button = QPushButton(tr("action_stop"))
        self.stop_button.clicked.connect(self.stop)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText(tr("budget_close"))
        close.rejected.connect(self.reject)
        self.body = dialog_body(self)
        for widget in (self.hint, self.cards, self.status, self.record, self.stop_button, close):
            self.body.addWidget(widget, 1 if widget is self.cards else 0)
        self.record.setVisible(self.records_forecast)
        self.view.setColumnHidden(_FORECAST_COLUMN, not self.records_forecast)
        self.view.setColumnHidden(_RESERVE_COLUMN, not self.records_forecast)
        if self.records_forecast:
            self._build_reserve()
        self.close_box = close
        self.refresh()

    def _build_table(self, unit: str) -> None:
        self.model = VolumesModel(self)
        self.model.unit = unit
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        for column, width in enumerate((140, 140, 90, 100, 100, 190, 115, 130, 110, 400)):
            self.view.setColumnWidth(column, text_scaled(width))
        self.view.setItemDelegateForColumn(_FREE_COLUMN, FreeSpaceDelegate(self.view))
        self.view.setItemDelegateForColumn(_FORECAST_COLUMN, forecast_view.SparklineDelegate(self.view))
        self.view.doubleClicked.connect(self._scan)
        install_copy(self.view)
        if self.records_forecast:
            self.cards = DialogCards(self.view, "volumes", "drive", (0, 1, 2), (4, 3, 5), (7, 8), (9, 10))
        else:
            self.cards = DialogCards(self.view, "bins", "archive", (0, 1), (7, 8), (5, 3))
        self.cards.tiles.setAccessibleName(tr("action_volumes" if self.records_forecast else "action_bins"))

    def _build_reserve(self) -> None:
        self.view.horizontalHeader().moveSection(_RESERVE_COLUMN, _FREE_COLUMN + 1)
        self.view.setColumnWidth(_RESERVE_COLUMN, text_scaled(155))
        self.reserve_label = QLabel(tr("volume_reserve"))
        self.reserve_label.setTextFormat(Qt.TextFormat.PlainText)
        self.reserve_label.setWordWrap(True)
        self.reserve = QSpinBox()
        self.reserve.setRange(0, MAX_THRESHOLD)
        self.reserve.setSuffix("%")
        self.reserve.setAccessibleName(tr("volume_reserve"))
        try:
            self.default_reserve = configuration(self.settings).threshold
        except ValueError:
            self.default_reserve = 10
        self.reserve.setSpecialValueText(f"{tr('volume_inherit')} ({self.default_reserve}%)")
        self.reserve.valueChanged.connect(self._reserve_preview)
        self.save_reserve = QPushButton(tr("volume_apply"))
        self.save_reserve.clicked.connect(self._save_reserve)
        self.reserve_row = DialogRow(self.reserve_label, self.reserve, self.save_reserve, stretch=0)
        self.reserve_row.setToolTip(tr("volume_reserve_hint"))
        self.body.insertWidget(self.body.indexOf(self.record), self.reserve_row)
        self.view.selectionModel().currentRowChanged.connect(self._select_reserve)
        self._select_reserve()

    def _select_reserve(self) -> None:
        row = self.view.currentIndex().data(Qt.ItemDataRole.UserRole)
        self.reserve_row.setEnabled(bool(row and row.volume_id) and not self.stop_button.isEnabled()
                                    and not self.worker.cancel.is_set())
        self.reserve.setValue((row.reserve or 0) if row else 0)
        self._reserve_preview()

    def _reserve_preview(self) -> None:
        row = self.view.currentIndex().data(Qt.ItemDataRole.UserRole)
        label = tr("volume_reserve")
        if row:
            percent = self.reserve.value() or self.default_reserve
            minimum = (row.total * percent + 99) // 100
            label += f" · {row.root} · {format_size(minimum, self.model.unit)}"
            if row.available is None:
                label += " · " + tr("dash_space_unknown")
            elif row.available < minimum:
                label += " · " + tr("volume_shortfall", amount=format_size(minimum - row.available, self.model.unit))
        self.reserve_label.setText(label)

    def _save_reserve(self) -> None:
        index = self.proxy.mapToSource(self.view.currentIndex())
        row = self.model.row_at(index.row())
        if not row or not row.volume_id or self._closed or not self.reserve_row.isEnabled():
            return
        save_reserve(self.settings, row.volume_id, self.reserve.value())
        self._show(self.model.rows(), self._count)
        self.view.selectRow(self.proxy.mapFromSource(self.model.index(index.row(), 0)).row())
        self.reserve_changed.emit()

    def refresh(self) -> None:
        """Replace a completed survey and refresh capacity/Trash after an explicit OS operation."""
        if self._closed:
            return
        previous = getattr(self, "worker", None)
        if previous is not None:
            previous.cancel.set()
            retire_worker(previous, self)
        if self.records_forecast:
            self.reserve_row.setEnabled(False)
        self.status.setText(tr("volume_reading"))
        self.stop_button.setEnabled(True)
        store, notice = self._forecast_store()
        self.model.recording = store is not None
        self.worker = VolumesWorker(self, store, self._clock)
        worker = self.worker
        worker.ready.connect(lambda rows, count, late: self.worker is worker
                             and self._deliver(rows, count, late or notice))
        queue_worker(worker, lambda: not self._closed and self.worker is worker and not worker.cancel.is_set(), self)

    def _forecast_store(self) -> tuple[ForecastStore | None, tuple[str, dict] | None]:
        """The store the next survey records into: None while recording is off or no data folder exists."""
        if not self.records_forecast or not self.record.isChecked():
            return None, None
        if self._store is not None:
            return self._store, None
        path = forecast_view.forecast_file()
        return (None, ("forecast_unavailable", {})) if path is None else (ForecastStore(path), None)

    def _set_recording(self, enabled: bool) -> None:
        """Persist the recording choice; the next survey (started now) follows it."""
        self.settings.setValue(forecast_view.SETTING, enabled)
        self.refresh()

    def _deliver(self, rows: list[Volume], count: int, notice: tuple[str, dict] | None) -> None:
        """Keep the forecast notice beside the rows; subclasses override ``_show(rows, count)`` only."""
        self._notice = notice
        self._show(rows, count)

    def _show(self, rows: list[Volume], count: int) -> None:
        if self._closed or self.worker.cancel.is_set():
            return
        self._count = count
        if self.records_forecast:
            rows = [replace(r, reserve=volume_reserve(self.settings, r.volume_id)) for r in rows]
        self.stop_button.setEnabled(False)
        self.model.set_rows(rows)
        if self.records_forecast:
            if rows:
                self.view.selectRow(0)
            self._select_reserve()
        summary = tr("volume_summary", shown=format_count(len(rows)), count=format_count(count))
        alerts = [row.root for row in rows if row.forecast and row.forecast.surge]
        if alerts:
            summary += "\n" + tr("trend_surge") + " · " + ", ".join(alerts)
        if self.records_forecast:
            low = [r.root for r in rows
                   if r.available is not None and r.available * 100 < r.total * (r.reserve or self.default_reserve)]
            if low:
                summary += "\n" + tr("volume_below", roots=", ".join(low))
        notice = self._notice
        self.status.setText(summary if notice is None else f"{summary}\n{tr(notice[0], **notice[1])}")

    def _scan(self, index) -> None:
        row = index.data(Qt.ItemDataRole.UserRole)
        if isinstance(row, Volume):
            self.accept()
            self.scan_requested.emit(row.root)

    def stop(self) -> None:
        """Cancel the volume/Trash survey; native calls finish before the worker returns."""
        self.worker.cancel.set()
        self.stop_button.setEnabled(False)
        self.status.setText(tr("scan_cancelled"))

    def shutdown(self, *, wait: bool = True) -> None:
        """Join the owned survey before destroying the modal view."""
        self._closed = True
        self.worker.cancel.set()
        if wait:
            wait_for(self.worker)

    def done(self, result: int) -> None:
        """Qt: ignore queued replies and join before closing."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
