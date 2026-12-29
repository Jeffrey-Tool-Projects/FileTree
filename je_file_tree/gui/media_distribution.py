"""An opt-in, cancellable view of picture and video resolution and file-size distributions."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import partial
import threading
import time

from PySide6.QtCore import (
    QBuffer, QEvent, QIODevice, QItemSelection, QItemSelectionModel, QObject, QSignalBlocker, Qt, Signal,
    QThread, QTimer,
)
from PySide6.QtGui import QImageReader, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialogButtonBox, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QTableView, QTabWidget, QWidget,
)

from je_file_tree import media_properties
from je_file_tree.core.analysis import extension_of
from je_file_tree.core.media_breakdown import DURATION_LIMITS, GROUP_FIELDS, group_media
from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_share, format_size, format_time
from je_file_tree.core.media_distribution import (
    MAX_FILES, MAX_RESOLUTIONS, SIZE_LIMITS, Category, FormatReport, Issue, MediaBucket, MediaDistribution,
    MediaChanges, MediaFile, MediaReaders,
    media_distribution,
)
from je_file_tree.core.media_cache import IndexedMediaCache, MediaCache
from je_file_tree.core.media_flags import FLAGS, bitrate, export_media, media_flags
from je_file_tree.core.scan_index import open_index
from je_file_tree.gui.index_options import configured_index
from je_file_tree.core.media_readers import reader_count
from je_file_tree.core.node import Node
from je_file_tree.core.review_queue import Source
from je_file_tree.gui import file_actions
from je_file_tree.gui.media_preview import MediaPreview
from je_file_tree.gui.media_gallery import Gallery
from je_file_tree.gui.dialog_cards import DialogCards, DialogCheckBox, DialogRow, dialog_body
from je_file_tree.gui.elided_label import ElidedLabel
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import format_duration, tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.report_output import choose_report, target_check
from je_file_tree.gui.review_queue import QueueStatus
from je_file_tree.gui.scan_worker import ExportWorker, wait_for
from je_file_tree.core.pacing import TaskControl
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.task_sources import track_for
from je_file_tree.gui.worker_lifecycle import WorkerDialog, after_threads, queue_worker
from je_file_tree.picture_probe import animation_hint, probe_picture
from je_file_tree.video_probe import probe_video_info as probe_video, refresh_video_probe

_CACHE = MediaCache()


def _media_size(size: int, unit: str) -> str:
    """Keep small nonempty images distinguishable from empty files at one decimal place."""
    if unit == "MB" and 0 < size * 10 < 1 << 20:
        return "< 0.1 MB"
    return format_size(size, unit)


def picture_dimensions(data: bytes) -> tuple[int, int]:
    """Ask the same Qt reader as Preview for the encoded size without requesting decoded pixels."""
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    return size.width(), size.height()


@dataclass(frozen=True)
class MediaRefresh:
    changes: MediaChanges
    quick: bool
    cache: bool
    readers: int


class MediaWorker(QThread):
    progress = Signal(object)

    def __init__(self, root: Node, parent: QWidget, previous: MediaDistribution | None = None) -> None:
        super().__init__(parent)
        self.root = root
        self.previous = previous
        self.changes: MediaChanges | None = None
        self.control = self.cancel = TaskControl()
        self.result: MediaDistribution | None = None
        self._next = 0.0
        self.index_config = configured_index(parent)
        self.use_cache = True
        self.extended = False
        self.quick = False
        self.workers = 0
        self.total = self.completed = 0

    def run(self) -> None:
        if not self.quick:
            refresh_video_probe()
        automatic = not self.workers
        self.workers = reader_count(self.root, self.workers)
        video = partial(probe_video, extended=True) if self.extended else probe_video
        with open_index(self.index_config if self.use_cache else None) as index:
            cache = IndexedMediaCache(index, _CACHE) if index else _CACHE
            readers = MediaReaders(partial(probe_picture, picture=picture_dimensions), video,
                                   cache=cache if self.use_cache else None, workers=self.workers, quick=self.quick,
                                   on_total=self._set_total, animation=animation_hint,
                                   on_limit=self._limit if automatic else None)
            self.result = media_distribution(self.root, readers, self.cancel, self._progress,
                                             previous=self.previous, changes=self.changes)

    def _limit(self, limit: int) -> None:
        self.workers = limit

    def _set_total(self, count: int) -> None:
        self.control.checkpoint()
        self.total = count

    def _progress(self, counts: Counter[Category]) -> None:
        self.control.checkpoint()
        self.completed += 1
        now = time.monotonic()
        if not self.cancel.is_set() and now >= self._next:
            self._next = now + .2
            self.progress.emit(counts.copy())


class GroupWorker(QThread):
    """Keep optional EXIF reads and high-cardinality folder grouping off the GUI thread."""

    def __init__(self, result: MediaDistribution, field: str, parent: QWidget):
        super().__init__(parent)
        self.result = result
        self.field = field
        self.cancel = threading.Event()
        self.rows: list[MediaBucket] | None = None
        self.skipped = 0

    def _skip(self, _node: Node) -> None:
        self.skipped += 1

    def run(self) -> None:
        self.rows = group_media(self.result.entries, self.field, self.cancel, media_properties.photo_tags, self._skip)


def _breakdown_label(value) -> str:
    if value is None:
        return tr("size_unknown")
    if isinstance(value, str):
        return value
    if value == len(DURATION_LIMITS):
        return "≥ " + format_duration(DURATION_LIMITS[-1])
    low = 0 if not value else DURATION_LIMITS[value - 1]
    return f"{format_duration(low)} – < {format_duration(DURATION_LIMITS[value])}"


class DistributionModel(_TableModel[MediaBucket]):
    def __init__(self, title: str, unit: str, parent: QWidget):
        self.title = title
        self.total = 0
        super().__init__(parent)
        self.unit = unit

    def label(self, row: MediaBucket) -> str:
        value = row.value
        if self.title == "media_breakdown":
            return _breakdown_label(value)
        if value == Category.VECTOR:
            return tr("distribution_vector")
        if value is None:
            return tr("distribution_unknown")
        if isinstance(value, tuple):
            return f"{value[0]} × {value[1]}"
        low = 0 if not value else SIZE_LIMITS[value - 1]
        # Small boundaries would round to zero with fixed GB or TB units.
        unit = "MB" if self.unit == "MB" else AUTO_UNIT
        if value == len(SIZE_LIMITS):
            return f"≥ {format_size(low, unit)}"
        return f"{format_size(low, unit)} – < {format_size(SIZE_LIMITS[value], unit)}"

    def _share(self, row: MediaBucket) -> float:
        return row.size / self.total if self.total else 0.0

    def _sort_group(self, row: MediaBucket):
        if self.title == "media_breakdown":
            return (row.value is not None, row.value)
        if row.value == Category.VECTOR:
            return (-1, -1)
        return row.value if row.value is not None else (0, 0)

    def build_columns(self) -> tuple[Column[MediaBucket], ...]:
        return (Column("column_type", lambda row: tr("category_" + row.kind), lambda row: row.kind),
                Column(self.title, self.label, self._sort_group, tip=self.label),
                Column("column_files", lambda row: format_count(row.count), lambda row: row.count, numeric=True),
                Column("column_size", lambda row: _media_size(row.size, self.unit), lambda row: row.size, numeric=True),
                Column("column_share_total", lambda row: format_share(self._share(row)), self._share, numeric=True))


def _resolution(entry: MediaFile) -> str:
    if canvas := entry.canvas:
        parts = ["SVG"]
        if canvas.width or canvas.height:
            parts.append(f"{tr('distribution_canvas')} {canvas.width or '?'} × {canvas.height or '?'}")
        if canvas.view_box:
            parts.append("viewBox " + " ".join(f"{v:g}" for v in canvas.view_box))
        return " · ".join(parts)
    if entry.resolution is None:
        return tr("distribution_unknown")
    width, height = entry.resolution
    return f"{width} × {height}"


def _reason(entry: MediaFile) -> str:
    return tr(f"distribution_reason_{entry.issue}") if entry.issue else ""


def _counted(entry: MediaFile) -> str:
    return (entry.counted.path or entry.counted.name) if entry.counted else ""


def _detail(entry: MediaFile) -> str:
    return _resolution(entry) if entry.canvas or not entry.issue else _reason(entry)


class IssueModel(_TableModel[MediaFile]):
    """Explain each path without making unverified sources actionable."""

    def build_columns(self) -> tuple[Column[MediaFile], ...]:
        return (
            Column("distribution_state", lambda f: tr(f"distribution_{f.category}"),
                   lambda f: (f.failed, f.category)),
            Column("column_name", lambda f: f.node.name, lambda f: f.node.name.casefold(), tip=lambda f: f.node.path),
            Column("distribution_reason", _detail, lambda f: f.issue or "", tip=_detail),
            Column("column_path", lambda f: f.node.path or "", lambda f: f.node.path or "", tip=lambda f: f.node.path),
            Column("distribution_counted", _counted, _counted, tip=_counted),
            Column("media_error", lambda f: f.error, lambda f: f.error, tip=lambda f: f.error),
        )


def _format(entry: MediaFile) -> str:
    return extension_of(entry.node.name).lstrip(".").upper()


def _bitrate(entry: MediaFile) -> str:
    rate = bitrate(entry)
    return tr("media_bitrate_value", rate=f"{rate / 1e6:,.1f}") if rate is not None else ""


def _flags(entry: MediaFile) -> str:
    return " · ".join(tr(f"media_flag_{flag}") for flag in media_flags(entry))


def _duration(entry: MediaFile) -> str:
    return format_duration(entry.duration) if entry.duration else ""


class FormatModel(_TableModel[FormatReport]):
    def build_columns(self) -> tuple[Column[FormatReport], ...]:
        return (
            Column("media_survey_format", lambda r: r.suffix[1:].upper(), lambda r: r.suffix),
            Column("column_files", lambda r: format_count(len(r.files)), lambda r: len(r.files), numeric=True),
            Column("media_rate", lambda r: format_share(r.rate) if r.attempts else "—", lambda r: r.rate, numeric=True),
            Column("media_attempts", lambda r: f"{r.success:,} / {r.attempts:,}", lambda r: r.attempts, numeric=True),
            Column("media_hits", lambda r: format_count(r.cached), lambda r: r.cached, numeric=True),
            Column("media_time", lambda r: f"{r.elapsed_ns / 1e6:,.2f}", lambda r: r.elapsed_ns, numeric=True),
        )


class MediaFilesModel(_TableModel[MediaFile]):
    """Keep the original scanned node attached to the row through every sort."""

    def selected_rows(self, selection: QItemSelectionModel) -> list[int]:
        """Read whole rows in Qt selection order. Let Qt combine any split column ranges."""
        # Windows Qt offscreen, 10k media rows, six alternating pairs (U-20261229-22).
        # Reading a full range took 0.74 ms vs 710.89 ms for selectedRows checking every cell.
        spans = selection.selection()
        last = self.columnCount() - 1
        if any(not span.isValid() or span.left() != 0 or span.right() != last for span in spans):
            return [index.row() for index in selection.selectedRows()]
        return [row for span in spans for row in range(span.top(), span.bottom() + 1)]

    def build_columns(self) -> tuple[Column[MediaFile], ...]:
        return (
            Column("column_name", lambda f: f.node.name, lambda f: f.node.name.casefold()),
            Column("column_size", lambda f: _media_size(f.node.size, self.unit), lambda f: f.node.size, numeric=True),
            Column("distribution_resolution", _resolution, lambda f: f.resolution or (0, 0), tip=_resolution),
            Column("column_modified", lambda f: format_time(f.node.modified), lambda f: f.node.modified),
            Column("column_path", lambda f: f.node.path or "", lambda f: f.node.path or "", tip=lambda f: f.node.path),
            Column("distribution_reason", lambda f: _reason(f) or tr("distribution_ok"), lambda f: f.issue or "",
                   tip=_reason),
            Column("media_survey_format", _format, _format),
            Column("media_survey_duration", _duration, lambda f: f.duration),
            Column("media_survey_codec", lambda f: f.codec, lambda f: f.codec),
            Column("media_bitrate", _bitrate, lambda f: bitrate(f) or 0, numeric=True),
            Column("media_flags", _flags, media_flags, tip=_flags),
        )


class MediaDialog(WorkerDialog):
    """The dialog owns its source reader until a nonblocking join. Opening it never reads any files."""

    def __init__(self, root: Node, unit: str, *, partial: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self.owner = parent  # the window, also after the workspace hosts this dialog as its media page
        self.setWindowTitle(tr("action_media_distribution"))
        fit_window(self, 880, 560)
        self.root, self.partial = root, partial
        self.unit = "MB" if unit == AUTO_UNIT else unit
        self._closed = False
        self.worker: MediaWorker | None = None
        self.tabs = QTabWidget()
        self.distribution: MediaDistribution | None = None
        self._started, self._hints = False, []
        self.resolutions = self._tab("distribution_resolution")
        self.sizes = self._tab("distribution_band")
        self._build_issues()
        self._build_formats()
        self._build_breakdown()
        self.requested_trash: list[Node] = []
        self.details = QPushButton(tr("distribution_files"))
        self.details.setEnabled(False)
        self.details.clicked.connect(self._open_files)
        self.tabs.currentChanged.connect(self._update_details)
        self.details.setAutoDefault(False)
        self.back = QPushButton(tr("distribution_back"))
        self.back.setAutoDefault(False)
        self.back.clicked.connect(self._back)
        self._build_file_actions()
        self._build_file_table()
        self.gallery = Gallery(self)
        self._build_controls()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.hint = QLabel(tr("distribution_hint"))
        self.hint.setWordWrap(True)
        self.counted = ElidedLabel()
        self.counted.hide()
        self.path = ElidedLabel()
        self.path.hide()
        self.selection = QLabel()
        self.selection.setWordWrap(True)
        self.selection.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.read = self._read_button()
        self.stop = QPushButton(tr("action_stop"))
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self._stop)
        self.pause = QPushButton(tr("scan_pause"))
        self.pause.clicked.connect(self._toggle_pause)
        self._layout_dialog()
        self._show_details(False)

    def retranslate(self) -> None:
        """Show the page in the current language (``media_retranslate``)."""
        from je_file_tree.gui.media_retranslate import retranslate_media  # noqa: PLC0415 - only on a switch
        self.queue_status.hide()
        retranslate_media(self)

    def _build_breakdown(self) -> None:
        self.group_worker: GroupWorker | None = None
        self.breakdown = self._tab("media_breakdown")
        self.group_page = self.tabs.widget(self.tabs.count() - 1)
        self.group_by = QComboBox()
        self.group_by.setAccessibleName(tr("media_breakdown"))
        for field in GROUP_FIELDS:
            self.group_by.addItem(tr(field), field)
        self.group_by.currentIndexChanged.connect(self._regroup)
        self.group_status = QLabel()
        self.group_status.setWordWrap(True)
        self.group_stop = QPushButton(tr("disks_refresh"))
        self.group_stop.setAutoDefault(False)
        self.group_stop.setEnabled(False)
        self.group_stop.clicked.connect(self._toggle_group)
        self.group_row = DialogRow(self.group_by, self.group_status, self.group_stop, stretch=1)
        self.group_row.hide()
        self.tabs.currentChanged.connect(self._group_tab)

    def _build_controls(self) -> None:
        self.all_files = QPushButton(tr("media_survey_all"))
        self.all_files.clicked.connect(self._open_all)
        self.all_files.setEnabled(False)
        self.cache = DialogCheckBox(tr("media_survey_cache"))
        self.cache.setToolTip(tr("media_survey_cache_tip"))
        self.cache.setChecked(True)
        self.extended = DialogCheckBox(tr("media_survey_extended"))
        self.extended.hide()
        self.readers = QComboBox()
        self.readers.setAccessibleName(tr("media_survey_auto"))
        self.readers.addItem(tr("media_survey_auto"), 0)
        for n in (1, 2, 4, 8):
            self.readers.addItem(tr("media_survey_readers", n=n), n)
        self.mode = QComboBox()
        self.mode.setAccessibleName(tr("media_mode"))
        self.mode.setToolTip(tr("media_mode_hint"))
        self.mode.addItem(tr("media_full"), False)
        self.mode.addItem(tr("media_quick"), True)
        self.reader_row = DialogRow(self.mode, self.readers, self.cache, self.extended)
        self.filter = QLineEdit()
        self.filter.setAccessibleName(tr("media_survey_filter"))
        self.filter.setPlaceholderText(tr("media_survey_filter"))
        self.filter.setClearButtonEnabled(True)
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr("media_survey_kind"))
        self.kind.addItem(tr("largest_show_all"), "")
        for key in ("images", "video"):
            self.kind.addItem(tr(f"category_{key}"), key)
        self.kind.addItem(tr("gallery_animation"), "animated")
        self.kind.addItem(tr("distribution_vector"), "vector")
        self.kind.addItem(tr("distribution_issues"), "issues")
        for flag in FLAGS:
            self.kind.addItem(tr(f"media_flag_{flag}"), f"flag:{flag}")
        self.filter_row = DialogRow(self.kind, self.filter, stretch=1)
        self.kind.currentIndexChanged.connect(self._filter_files)
        self._debounce = QTimer(self)
        self._debounce.setInterval(180)
        self._debounce.setSingleShot(True)
        self._debounce.timeout.connect(self._filter_files)
        self.filter.textChanged.connect(self._schedule_filter)
        self._source: list[MediaFile] = []
        self._filtered: list[MediaFile] = []
        self._offset = 0
        self._more = QTimer(self)
        self._more.setSingleShot(True)
        self._more.timeout.connect(self._filter_chunk)
        self.preview = MediaPreview(self)
        self.inspect_file = QPushButton(tr("preview_show"))
        self.inspect_file.clicked.connect(self._preview)
        self.reveal = QPushButton(tr("review_open_folder"))
        self.reveal.clicked.connect(self._reveal)
        for button in (self.all_files, self.inspect_file, self.reveal):
            button.setAutoDefault(False)

    def _layout_dialog(self) -> None:
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        # The page holds the scan while it is open; its Close is what lets new scans and file operations go
        # on, so it says which page it closes and why (UI plan #309).
        self.close_page = close.button(QDialogButtonBox.StandardButton.Close)
        self.close_page.setText(tr("media_close_page"))
        self.close_page.setToolTip(tr("media_close_page_tip"))
        layout = dialog_body(self)
        layout.addWidget(self.hint)
        layout.addWidget(self.reader_row)
        layout.addWidget(self.issue_filter)
        layout.addWidget(self.changed)
        layout.addWidget(self.filter_row)
        layout.addWidget(self.group_row)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.gallery.controls)
        layout.addWidget(self.file_table, 1)
        layout.addWidget(self.gallery, 1)
        layout.addWidget(self.gallery.caption)
        layout.addWidget(self.preview)
        self.progress_bar = QProgressBar()
        self.progress_bar.setAccessibleName(tr("action_media_distribution"))
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status)
        layout.addWidget(self.path)
        layout.addWidget(self.counted)
        layout.addWidget(self.selection)
        self.queue_status = QueueStatus()
        layout.addWidget(self.queue_status)
        self.export = QPushButton(tr("media_export"))
        self.export.setEnabled(False)
        self.export.setAutoDefault(False)
        self.export.setToolTip(tr("media_export_tip"))
        self.export.clicked.connect(self._export)
        layout.addWidget(DialogRow(self.read, self.retry, self.pause, self.stop, self.details, self.all_files,
                                   self.back, self.inspect_file, self.reveal, self.queue_button,
                                   self.trash, self.export, close, stretch=12))

    def _build_file_actions(self) -> None:
        self.trash = QPushButton(tr("action_trash"))
        self.trash.setAutoDefault(False)
        self.trash.setEnabled(False)
        self.trash.clicked.connect(self._request_trash)
        self.queue_button = QPushButton(tr("queue_add"))
        self.queue_button.setAutoDefault(False)
        self.queue_button.setEnabled(False)
        self.queue_button.clicked.connect(self._queue_files)

    def _queue_files(self) -> None:
        if self._closed or self.worker is not None or self.gallery.controls.isHidden():
            return
        selection = self.file_table.selectionModel()
        if (queue := getattr(self.owner, "review_queue", None)) and (rows := self.files.selected_rows(selection)):
            nodes = [self.files.row_at(row).node for row in rows]
            result = queue.add(nodes, Source.MEDIA)
            if result is not None and not result.rejected:
                self.file_table.clearSelection()
            elif result is not None and (result.added or result.existing):
                refused = set(result.rejected)
                self._keep_selected([row for row, node in zip(rows, nodes, strict=True) if node in refused])
            self.queue_status.report(result)

    def _keep_selected(self, rows: list[int]) -> None:
        # Windows Qt offscreen, 5k adjacent rows: selectedRows took 263 ms separately, 9 ms as one range.
        rows.sort()
        remaining = QItemSelection()
        first = 0
        for pos, row in enumerate(rows):
            if pos + 1 < len(rows) and rows[pos + 1] == row + 1:
                continue
            remaining.select(self.files.index(rows[first], 0), self.files.index(row, self.files.columnCount() - 1))
            first = pos + 1
        self.file_table.selectionModel().select(remaining, QItemSelectionModel.ClearAndSelect)

    def _build_formats(self) -> None:
        self.formats = FormatModel(self)
        self.format_table = QTableView()
        table = self.format_table
        table.setModel(self.formats)
        table.setAccessibleName(tr("media_formats"))
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSortingEnabled(True)
        table.sortByColumn(5, Qt.SortOrder.DescendingOrder)
        table.horizontalHeader().setStretchLastSection(True)
        install_copy(table)
        table.selectionModel().selectionChanged.connect(self._update_details)
        table.activated.connect(self._open_files)
        self.tabs.addTab(table, tr("media_formats"))

    def _build_issues(self) -> None:
        self.issue_groups: list[list[MediaFile]] = []
        self.issue_filter = QComboBox()
        self.issue_filter.setAccessibleName(tr("distribution_filter"))
        self.issue_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.issue_filter.currentIndexChanged.connect(self._filter_issues)
        self.issue_filter.hide()
        self.issues = IssueModel(self)
        self.issue_table = QTableView()
        self.issue_table.setAccessibleName(tr("distribution_issues"))
        self.issue_table.setModel(self.issues)
        self.issue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.issue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.issue_table.setSortingEnabled(True)
        self.issue_table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        for column, width in enumerate((165, 190, 340, 440, 440)):
            self.issue_table.setColumnWidth(column, text_scaled(width))
        install_copy(self.issue_table)
        self.issue_table.selectionModel().selectionChanged.connect(self._update_details)
        self.tabs.addTab(self.issue_table, tr("distribution_issues"))
        self.requested_changes: MediaRefresh | None = None
        self.changed = QPushButton(tr("media_changed"))
        self.changed.setToolTip(tr("media_changed_hint"))
        self.changed.setAutoDefault(False)
        self.changed.hide()
        self.changed.clicked.connect(self._request_changes)
        self.retry = QPushButton(tr("media_retry_full"))
        self.retry.setAutoDefault(False)
        self.retry.setEnabled(False)
        self.retry.clicked.connect(lambda: self._start(retry=True))

    def _build_file_table(self) -> None:
        self.files = MediaFilesModel(self)
        self.files.unit = self.unit
        self.file_table = QTableView()
        self.file_table.setAccessibleName(tr("distribution_files"))
        self.file_table.setModel(self.files)
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_table.setSortingEnabled(True)
        self.file_table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        for column, width in enumerate((220, 110, 130, 160, 420, 340, 105, 140, 140)):
            self.file_table.setColumnWidth(column, text_scaled(width))
        install_copy(self.file_table)
        self.file_table.selectionModel().selectionChanged.connect(self._selection_changed)
        # Delete reaches the table as a key, ahead of the window's own Delete action when this dialog is a
        # page of the workspace (that action would only say the scan is busy).
        self.file_table.installEventFilter(self)

    def _read_button(self) -> QPushButton:
        button = QPushButton(tr("distribution_start"))
        button.setAutoDefault(False)
        button.setProperty("role", "primary")  # nothing on this page is known before it
        button.clicked.connect(self._start)
        return button

    def _tab(self, key: str) -> DistributionModel:
        model = DistributionModel(key, self.unit, self)
        table = QTableView()
        table.setModel(model)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSortingEnabled(True)
        table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        for column, width in enumerate((140, 240, 105, 150, 120)):
            table.setColumnWidth(column, text_scaled(width))
        install_copy(table)
        cards = DialogCards(table, key, "video", (0, 1), (2, 3, 4))
        cards.tiles.setAccessibleName(tr(key))
        self._hints += [EmptyHint(view, self._empty_text) for view in (table, cards.tiles)]
        table.selectionModel().selectionChanged.connect(self._update_details)
        table.activated.connect(self._open_files)
        self.tabs.addTab(cards, tr(key))
        return model

    def _empty_text(self) -> str:
        """Before the first reading: which button fills the list. Later the page's own status explains it."""
        return "" if self._started else tr("media_empty", button=tr("distribution_start"))

    def _group_tab(self) -> None:
        active = self.tabs.currentWidget() is self.group_page
        self.group_row.setVisible(active)
        if active and not self.breakdown.rowCount():
            self._regroup()
        elif not active and self.group_worker is not None:
            self.group_worker.cancel.set()

    def _toggle_group(self) -> None:
        if self.group_worker is None:
            self._regroup()
        else:
            self.group_worker.cancel.set()
            self.group_stop.setEnabled(False)

    def _regroup(self) -> None:
        if self.group_worker is not None:
            self.group_worker.cancel.set()
        self.breakdown.set_rows(())
        self.group_status.clear()
        if self._closed or self.worker or self.distribution is None or self.tabs.currentWidget() is not self.group_page:
            return
        self.group_stop.setText(tr("action_stop"))
        self.group_stop.setEnabled(True)
        self.group_status.setText(tr("media_group_running"))
        worker = self.group_worker = GroupWorker(self.distribution, self.group_by.currentData(), self)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._group_ready(worker), self))
        queue_worker(worker, lambda: not self._closed and not worker.cancel.is_set(), self,
                     discarded=lambda: self._group_ready(worker))

    def _group_ready(self, worker: GroupWorker) -> None:
        worker.deleteLater()
        if self.group_worker is not worker:
            return
        self.group_worker = None
        if self._closed or worker.result is not self.distribution:
            return
        self.group_stop.setText(tr("disks_refresh"))
        self.group_stop.setEnabled(self.worker is None)
        if worker.cancel.is_set():
            self.group_status.setText(tr("namespace_reason_cancelled"))
            return
        if worker.rows is None:
            self.group_status.setText(tr("distribution_failed"))
            return
        self.breakdown.total = sum(row.size for row in worker.rows)
        self.breakdown.set_rows(worker.rows)
        summary = tr("media_group_summary", count=format_count(len(worker.rows)),
                     size=_media_size(self.breakdown.total, self.unit))
        if worker.skipped:
            summary += f" · {tr('distribution_skip')} {format_count(worker.skipped)}"
        self.group_status.setText(summary)

    def _show_details(self, visible: bool) -> None:
        self.queue_status.hide()
        self.group_row.setVisible(not visible and self.tabs.currentWidget() is self.group_page)
        self.queue_button.setVisible(visible and hasattr(self.owner, "review_queue"))
        for widget in (self.tabs, self.status, self.details, self.read, self.all_files, self.reader_row):
            widget.setVisible(not visible)
        self.stop.setVisible(not visible and self.worker is not None)
        self.pause.setVisible(not visible and self.worker is not None)
        self.retry.setVisible(not visible and self.distribution is not None and self.distribution.can_retry)
        self.changed.setVisible(not visible and self.worker is None and self._has_changes())
        self.gallery.toggle.setChecked(False)
        for widget in (self.file_table, self.gallery.controls, self.selection, self.back, self.trash,
                       self.inspect_file, self.reveal, self.filter_row):
            widget.setVisible(visible)

    def _update_details(self) -> None:
        current = self.tabs.currentWidget()
        diagnostics = current is self.issue_table
        self.issue_filter.setVisible(diagnostics and self.issue_filter.count() > 1)
        self.details.setVisible(not diagnostics)
        formats = current is self.format_table
        table = current if isinstance(current, QTableView) else current.table
        selected_group = not diagnostics and table.selectionModel().hasSelection()
        self.details.setEnabled(self.worker is None and selected_group)
        selected = self.issue_table.selectionModel().selectedRows() if diagnostics else []
        self.path.setVisible(bool(selected))
        self.counted.hide()
        if selected:
            entry = self.issues.row_at(selected[0].row())
            self.path.setText(entry.node.path or entry.node.name)
            self.hint.setText(_detail(entry))
            if entry.counted:
                self.counted.setText(f"{tr('distribution_counted')} · {_counted(entry)}")
                self.counted.show()
        elif current is self.group_page:
            self.hint.setText(tr("media_group_hint"))
        else:
            self.hint.setText(tr("media_format_hint" if formats else "distribution_hint"))

    def _open_format(self) -> None:
        selected = self.format_table.selectionModel().selectedRows()
        if self.worker is not None or not selected:
            return
        row = self.formats.row_at(selected[0].row())
        index = self.issue_filter.findData(row.suffix)
        if index < 0:
            index = len(self.issue_groups)
            self.issue_groups.append(row.files)
            self.issue_filter.addItem(f"{row.suffix} ({format_count(len(row.files))})", row.suffix)
        self.issue_filter.setCurrentIndex(index)
        self.tabs.setCurrentWidget(self.issue_table)

    def _open_files(self) -> None:
        if self.tabs.currentWidget() is self.format_table:
            self._open_format()
            return
        if self.tabs.currentWidget() is self.issue_table:
            return
        table = self.tabs.currentWidget().table
        indexes = table.selectionModel().selectedIndexes()
        if self.worker is not None or not indexes:
            return
        bucket = table.model().row_at(indexes[0].row())
        label = f"{tr('category_' + bucket.kind)} · {table.model().label(bucket)}"
        self.hint.setText(tr("details_bucket", label=label,
                             count=format_count(bucket.count), size=_media_size(bucket.size, self.unit)))
        self._open_source(bucket.files, bucket.kind)

    def _open_all(self) -> None:
        if self.worker is None and self.distribution is not None:
            self.hint.setText(tr("media_survey_all"))
            self._open_source([f for f in self.distribution.entries if f.included], "")

    def _open_source(self, rows: list[MediaFile], kind: str) -> None:
        self._source = rows
        with QSignalBlocker(self.kind), QSignalBlocker(self.filter):
            self.kind.setCurrentIndex(self.kind.findData(kind))
            self.kind.setVisible(not kind)
            self.filter.clear()
        self.issue_filter.hide()
        self.counted.hide()
        self._show_details(True)
        self._filter_files()
        self.file_table.setFocus()

    def _schedule_filter(self) -> None:
        # Hidden rows must not remain selected during the debounce interval.
        self.queue_status.hide()
        self.file_table.clearSelection()
        self.files.set_rows(())
        self._more.stop()
        self._debounce.start()

    def _filter_files(self) -> None:
        self._debounce.stop()
        self._more.stop()
        if not self.filter.text().strip() and (not self.kind.currentData() or self.kind.isHidden()):
            self.files.set_rows(self._source)
            self._selection_changed()
            return
        self._offset = 0
        self._filtered = []
        self.files.set_rows(())
        self._selection_changed()
        self._filter_chunk()

    def _filter_chunk(self) -> None:
        # 100k nested photo paths took 602 ms in one pass. Keep incomplete results non-actionable.
        kind = self.kind.currentData()
        text = self.filter.text().strip().casefold()
        resolution = text.replace("×", "x").replace(" ", "")
        until = time.monotonic() + .006
        while self._offset < len(self._source):
            item = self._source[self._offset]
            self._offset += 1
            matches = (not kind or item.kind == kind or kind == "animated" and item.animated
                       or kind == "vector" and item.canvas or kind == "issues" and item.issue
                       or kind.startswith("flag:") and kind[5:] in media_flags(item))
            if matches and (
                    not text or text in (item.node.path or item.node.name).casefold() or text in item.codec.casefold()
                    or text in _duration(item).casefold()
                    or resolution in _resolution(item).casefold().replace("×", "x").replace(" ", "")):
                self._filtered.append(item)
            if time.monotonic() >= until:
                self._more.start(1)
                return
        self.files.set_rows(self._filtered)
        self._filtered = []
        self._selection_changed()

    def _preview(self) -> None:
        rows = self._selected_files()
        if len(rows) == 1:
            self.preview.request(rows[0])

    def _reveal(self) -> None:
        rows = self._selected_files()
        if len(rows) == 1 and (path := rows[0].node.path):
            file_actions.reveal_in_file_manager(path)

    def _back(self) -> None:
        self._debounce.stop()
        self._more.stop()
        self._filtered = []
        self.preview.stop()
        self._source = []
        self.files.set_rows(())
        self.path.hide()
        self.trash.setEnabled(False)
        self.hint.setText(tr("distribution_hint"))
        self._show_details(False)
        self._update_details()
        current = self.tabs.currentWidget()
        (current if isinstance(current, QTableView) else current.table).setFocus()

    def _selected_files(self) -> list[MediaFile]:
        return [self.files.row_at(row) for row in self.files.selected_rows(self.file_table.selectionModel())]

    def _export(self) -> None:
        """Write every surveyed file, failures and their reasons included, to a CSV file off the GUI thread."""
        distribution = self.distribution
        if distribution is None or self._closed or self.findChild(ExportWorker) is not None:
            return
        file, sources = choose_report(self, tr("media_export"), "media.csv", tr("csv_filter"))
        if not file or self._closed or distribution is not self.distribution:
            return
        entries = list(distribution.entries)
        check = target_check(file, sources)
        worker = ExportWorker(lambda: export_media(entries, check() or file), self)
        worker.done.connect(lambda count: self.status.setText(tr("media_exported", count=format_count(count))))
        worker.failed.connect(self._export_failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _export_failed(self, reason: str) -> None:
        if not self._closed and not getattr(self.owner, "_closing", False):
            QMessageBox.warning(self, tr("media_export"), tr("export_failed", reason=reason))

    def _selection_changed(self) -> None:
        self.queue_status.hide()
        entries = self._selected_files()
        self.gallery.selection_changed(len(entries))
        self.preview.stop()
        self.inspect_file.setEnabled(len(entries) == 1)
        self.reveal.setEnabled(len(entries) == 1)
        self.trash.setEnabled(bool(entries) and self.root.path is not None)
        self.queue_button.setEnabled(self.trash.isEnabled())
        self.path.setVisible(len(entries) == 1)
        if len(entries) == 1:
            entry = entries[0]
            self.path.setText(entry.node.path or entry.node.name)
            self.selection.setText(f"{_resolution(entry)} · {_media_size(entry.node.size, self.unit)}"
                                   f" · {format_time(entry.node.modified)}" + "".join(
                                       f" · {value}" for value in (_format(entry), entry.codec, _duration(entry))
                                       if value))
        else:
            total = sum(entry.node.size for entry in entries)
            self.selection.setText(tr("status_selected_many", count=format_count(len(entries)),
                                      size=_media_size(total, self.unit)))

    def _request_trash(self) -> None:
        if self._closed or self.worker is not None or self.gallery.controls.isHidden() or self.root.path is None:
            return
        self.requested_trash = [entry.node for entry in self._selected_files()]
        if self.requested_trash:
            self.accept()

    def _has_changes(self) -> bool:
        return bool(self.distribution and any(e.issue == Issue.CHANGED and e.node.parent
                                              for e in self.distribution.entries))

    def _request_changes(self) -> None:
        if self._closed or self.worker is not None or not self._has_changes():
            return
        self.requested_changes = MediaRefresh(self.distribution.changed_plan(), self.mode.currentData(),
                                             self.cache.isChecked(), self.readers.currentData())
        self.reject()

    def resume_changes(self, request: MediaRefresh) -> None:
        """Only reader preferences cross the refresh boundary, never selections."""
        self.mode.setCurrentIndex(self.mode.findData(request.quick))
        self.cache.setChecked(request.cache)
        self.readers.setCurrentIndex(self.readers.findData(request.readers))
        self._start(changes=request.changes)

    def _start(self, *, retry: bool = False, changes: MediaChanges | None = None) -> None:
        if self.worker is not None or self._closed:
            return
        if self.group_worker is not None:
            self.group_worker.cancel.set()
        self.group_by.setEnabled(False)
        self.group_stop.setEnabled(False)
        self.details.setEnabled(False)
        self.read.setEnabled(False)
        self._started = True
        for hint in self._hints:
            hint.refresh()
        self.reader_row.setEnabled(False)
        self.all_files.setEnabled(False)
        self.export.setEnabled(False)
        self.stop.setEnabled(True)
        self.stop.show()
        self.pause.setText(tr("scan_pause"))
        self.pause.setEnabled(True)
        self.pause.show()
        self.changed.hide()
        self.retry.hide()
        self.retry.setEnabled(False)
        worker = self.worker = MediaWorker(self.root, self, self.distribution if retry else None)
        worker.changes = changes
        worker.quick = not retry and self.mode.currentData()
        worker.use_cache = self.cache.isChecked()
        worker.extended = retry and self.extended.isChecked()
        worker.workers = self.readers.currentData()
        self._progress(Counter())
        # Shown after its first value: QProgressBar.setValue repaints a visible bar at once (about 1.6 ms
        # each time offscreen); the hidden bar takes the value and is painted with the next update.
        self.progress_bar.show()
        worker.progress.connect(self._progress)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._finish(worker), self))
        track_for(self.owner, worker, tr("action_media_distribution").rstrip("….").rstrip("…"),
                  target=self.root.path or "", cancel=lambda: self.worker is worker and self.stop.click(),
                  pause=lambda: self.worker is worker and self.pause.click())
        queue_worker(worker, lambda: not self._closed and not worker.cancel.is_set(), self,
                     discarded=lambda: self._finish(worker))

    def _progress(self, counts: Counter[Category]) -> None:
        if not self._closed and self.worker is not None and not self.worker.cancel.is_set():
            text = tr("distribution_progress", read=format_count(counts[Category.SUCCESS]),
                      skipped=format_count(counts[Category.SKIP]), failed=format_count(counts[Category.FAILURE]),
                      vectors=format_count(counts[Category.VECTOR]), links=format_count(counts[Category.LINK]),
                      unknown=format_count(counts[Category.UNKNOWN]))
            elapsed = self.worker.control.elapsed
            count = sum(counts.values())
            bar = self.progress_bar
            bar.setUpdatesEnabled(False)  # one scheduled repaint instead of a synchronous one per call
            try:
                bar.setRange(0, self.worker.total)
                bar.setValue(count)
                bar.setTextVisible(bool(self.worker.total))
            finally:
                bar.setUpdatesEnabled(True)
            speed = tr("media_survey_speed", files=format_count(count), time=format_duration(elapsed),
                       rate=format_count(round(count / max(elapsed, .1))))
            text = f"{text} · {speed}"
            if self.worker.workers:
                text += " · " + tr("live_limit", count=self.worker.workers)
            if count and count < self.worker.total and elapsed >= 1:
                remaining = elapsed * (self.worker.total - count) / count
                eta = tr("media_survey_eta", done=format_count(count), total=format_count(self.worker.total),
                         eta=format_duration(remaining))
                text = f"{text} · {eta}"
            self.status.setText(f"{tr('distribution_retry')} · {text}" if self.worker.previous else text)

    def _toggle_pause(self) -> None:
        if self.worker is not None:
            self.worker.control.toggle()
            self.pause.setText(tr("scan_resume" if self.worker.control.paused else "scan_pause"))

    def _stop(self) -> None:
        if self.worker is not None:
            self.worker.cancel.set()
            self.pause.setEnabled(False)
            self.stop.setEnabled(False)

    def _finish(self, worker: MediaWorker) -> None:
        worker.deleteLater()
        self.worker = None
        if self._closed:
            return
        self.read.setEnabled(True)
        self.group_by.setEnabled(True)
        self.group_stop.setEnabled(self.distribution is not None)
        self.reader_row.setEnabled(True)
        self.stop.setEnabled(False)
        result = worker.result
        self.stop.hide()
        self.pause.hide()
        self.progress_bar.hide()
        if worker.cancel.is_set() or result is None:
            self.status.setText(tr("namespace_reason_cancelled" if worker.cancel.is_set() else "distribution_failed"))
        else:
            self._display(result)
            stats = tr("media_survey_stats", threads=worker.workers, cached=format_count(result.cached),
                       time=format_duration(worker.control.elapsed))
            mode = tr("media_quick" if worker.quick else "media_full")
            self.status.setText(f"{self.status.text()} · {mode} · {stats}")
        self.all_files.setEnabled(bool(self.distribution and self.distribution.sizes))
        self.export.setEnabled(bool(self.distribution and self.distribution.entries))
        retry = self.distribution is not None and self.distribution.can_retry
        self.retry.setEnabled(retry)
        self.retry.setVisible(retry)
        self.changed.setVisible(self._has_changes())
        self.extended.setVisible(bool(self.distribution and any(
            e.issue == Issue.TIMEOUT for e in self.distribution.entries)))
        self._update_details()

    def _set_issues(self, entries: tuple[MediaFile, ...]) -> None:
        issues = list(entries)
        categories = defaultdict(list)
        groups = defaultdict(list)
        for entry in issues:
            categories[entry.category].append(entry)
            if entry.category in (Category.UNKNOWN, Category.FAILURE, Category.SKIP):
                groups[entry.issue, extension_of(entry.node.name)].append(entry)
        self.issue_groups = [issues]
        with QSignalBlocker(self.issue_filter):
            self.issue_filter.clear()
            self.issue_filter.addItem(f"{tr('largest_show_all')} ({format_count(len(issues))})")
            for category in Category:
                if rows := categories.get(category):
                    self.issue_groups.append(rows)
                    self.issue_filter.addItem(f"{tr('distribution_' + category)} ({format_count(len(rows))})")
            for (_, suffix), rows in sorted(groups.items(), key=lambda item: -len(item[1])):
                self.issue_groups.append(rows)
                state = tr(f"distribution_{rows[0].category}")
                self.issue_filter.addItem(f"{format_count(len(rows))} · {suffix} · {state} · {_reason(rows[0])}")
        self._filter_issues(0)

    def _filter_issues(self, index: int) -> None:
        self.issue_filter.setToolTip(self.issue_filter.currentText())
        self.issues.set_rows(self.issue_groups[index])
        self._update_details()

    def _display(self, result: MediaDistribution) -> None:
        self.distribution = result
        self._regroup()
        self._set_issues(result.entries)
        self.tabs.setTabText(2, f"{tr('distribution_issues')} ({format_count(self.issues.rowCount())})")
        total = sum(row.size for row in result.sizes)
        self.resolutions.total = self.sizes.total = total
        self.resolutions.set_rows(result.resolutions)
        self.sizes.set_rows(result.sizes)
        self.formats.set_rows(result.formats)
        self.format_table.resizeColumnsToContents()
        text = [tr("distribution_summary", read=format_count(result.read), size=_media_size(total, self.unit),
                   vectors=format_count(result.vectors), links=format_count(result.links),
                   unknown=format_count(result.unknown), failed=format_count(result.failed),
                   skipped=format_count(result.skipped))]
        if result.limited:
            text.append(tr("distribution_limit", count=format_count(MAX_FILES)))
        if result.truncated:
            text.append(tr("search_limited", shown=format_count(MAX_RESOLUTIONS)))
        if self.partial:
            text.append(tr("special_partial"))
        self.status.setText(" ".join(text))

    def shutdown(self, *, wait: bool = True) -> None:
        self._closed = True
        self.gallery.hide()  # Late paints must not restart thumbnail work during asynchronous shutdown.
        if self.group_worker is not None:
            self.group_worker.cancel.set()
        if wait:
            for worker in self.findChildren(GroupWorker):
                wait_for(worker)
        self._debounce.stop()
        self._more.stop()
        self.gallery.stop(wait=wait)
        self.preview.stop(wait=wait)
        self._stop()
        if wait and self.worker is not None:
            wait_for(self.worker)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        """Delete in the file list asks to move the selected files to the Recycle Bin."""
        if (watched is self.file_table and isinstance(event, QKeyEvent)
                and event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress)
                and event.matches(QKeySequence.StandardKey.Delete)):
            event.accept()
            if event.type() == QEvent.Type.KeyPress:
                self.trash.click()
            return True
        return super().eventFilter(watched, event)

    def pending_source_workers(self) -> tuple[QThread, ...]:
        """The owning window's readers, also while the dialog is a page inside it."""
        provider = getattr(self.owner, "pending_source_workers", None)
        return () if provider is None else provider()

    def done(self, result: int) -> None:
        if not self.defer_done(result):
            self.shutdown()
            super().done(result)
