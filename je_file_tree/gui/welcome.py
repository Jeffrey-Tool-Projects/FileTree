"""The first page, laid out like a file manager's start page: drives and common places as cards with
large icons, then the recently scanned folders; any of them is scanned in one click."""

from __future__ import annotations

from dataclasses import dataclass
import os
import threading

from PySide6.QtCore import QDir, QSize, QStandardPaths, QStorageInfo, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPalette, QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from je_file_tree.core.formatting import AUTO_UNIT, format_share, format_size
from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.gui.bin_labels import bin_caption, bin_key
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS
from je_file_tree.gui.cards import paint_badge
from je_file_tree.gui.entry_tiles import FOLDER_TINT
from je_file_tree.gui.icon_tile import IconTile
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.locale_font import emphasise
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import after_threads

_MAX_RECENT = 6
NEARLY_FULL = .9  # used share from which a drive's bar turns red
_DRIVE_COLUMNS = 2
_NEARLY_FULL_COLOUR = "#d13438"  # readable on light and dark surfaces
_TILE_COLUMNS = 3
_DRIVE_TINT = "#3b82c4"
_BADGE = 44
# Common places: (translation key, standard location, icon, tint). Tints follow the file-type colours of
# what usually lives there, so Pictures here is the colour of pictures in the charts.
_PLACES = (
    ("place_home", QStandardPaths.StandardLocation.HomeLocation, "home", FOLDER_TINT),
    ("place_desktop", QStandardPaths.StandardLocation.DesktopLocation, "desktop", "#1f9bb4"),
    ("place_documents", QStandardPaths.StandardLocation.DocumentsLocation, "document", "documents"),
    ("place_downloads", QStandardPaths.StandardLocation.DownloadLocation, "download", "#2e9d55"),
    ("place_pictures", QStandardPaths.StandardLocation.PicturesLocation, "image", "images"),
    ("place_music", QStandardPaths.StandardLocation.MusicLocation, "audio", "audio"),
    ("place_videos", QStandardPaths.StandardLocation.MoviesLocation, "video", "video"),
)


def common_places() -> list[tuple[str, str, str, str]]:
    """The user's common folders as (translation key, path, icon, tint), each path once.

    Only the paths the system names: nothing on disk is read, so a place that does not exist is
    reported by the scan like any other missing folder. A place the system maps to the home folder
    (an unset Music folder on Linux, say) is left out after Home itself.
    """
    places, seen = [], set()
    for key, location, name, tint in _PLACES:
        path = QStandardPaths.writableLocation(location)
        normal = os.path.normcase(os.path.normpath(path)) if path else ""
        if not path or normal in seen:
            continue
        seen.add(normal)
        places.append((key, path, name, CATEGORY_COLOURS.get(tint, tint)))
    return places


def drives() -> list[QStorageInfo]:
    """Mounted volumes that are ready and have a size, as shown on the welcome page."""
    return [volume for volume in QStorageInfo.mountedVolumes()
            if volume.isValid() and volume.isReady() and volume.bytesTotal() > 0]


@dataclass(frozen=True, slots=True)
class DriveSnapshot:
    """Copied native drive values; UI rendering never queries storage."""

    root: str
    name: str
    total: int
    available: int


class DriveWorker(QThread):
    """Discover native volumes on a cancellable worker, publishing copied values only."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()

    def run(self) -> None:
        """An in-progress OS query remains owned; canceled results never refresh the UI."""
        try:
            rows = []
            for volume in drives():
                if self.cancel.is_set():
                    return
                rows.append(DriveSnapshot(volume.rootPath(), volume.displayName(),
                                          volume.bytesTotal(), volume.bytesAvailable()))
            if not self.cancel.is_set():
                self.ready.emit(tuple(rows))
        except (OSError, ValueError) as error:
            if not self.cancel.is_set():
                self.failed.emit(str(error))


class WelcomePage(QWidget):
    """A big "choose a folder" button, one button per drive, and the recently scanned folders."""

    choose_folder_requested = Signal()
    scan_requested = Signal(str)
    scan_all_requested = Signal()
    overview_requested = Signal()
    bins_requested = Signal()
    presets_requested = Signal()
    bin_refresh_requested = Signal()
    drives_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._recent: list[str] = []
        self.drive_rows: tuple[DriveSnapshot, ...] = ()
        self._drive_worker: DriveWorker | None = None
        self._drive_refresh_pending = False
        self._closed = False
        self.unit = AUTO_UNIT
        self._bin_data: dict[str, TrashUsage] = {}
        self._bin_labels: dict[str, tuple[str, QLabel]] = {}
        self.drive_cards: list[DriveCard] = []
        self._title = QLabel()
        self._subtitle = QLabel()
        self._choose = QPushButton()
        self.scan_all = QPushButton()
        self.scan_all.clicked.connect(self.scan_all_requested)
        self._drives_title = QLabel()
        self._overview = QPushButton()
        self._overview.clicked.connect(self.overview_requested)
        self._bins = QPushButton()
        self.presets = QPushButton()
        self.presets.clicked.connect(self.presets_requested)
        self._bins.clicked.connect(self.bins_requested)
        self.bin_refresh = QPushButton()
        self.bin_refresh.clicked.connect(self.bin_refresh_requested)
        self._drives = QGridLayout()
        self._places_title = QLabel()
        self._places = QGridLayout()
        self._place_paths = common_places()
        self._shown_places: list[tuple[str, str, str, str]] | None = None  # the places the cards were made for
        self._shown_recent: list[str] | None = None
        self._recent_title = QLabel()
        self._recent_box = QGridLayout()
        self._tip = QLabel()
        self._workflow = QLabel()
        self._build()
        self.retranslate()
        self._drive_timer = QTimer(self)
        self._drive_timer.setSingleShot(True)
        self._drive_timer.timeout.connect(self.refresh_drives)
        self._drives_requested = False  # discovery starts when the page is first shown (showEvent)

    def showEvent(self, event: QShowEvent) -> None:
        """Qt: query drives once the page is first visible.

        Not from the constructor: a window that is never shown must not start a native worker later,
        from whatever event loop runs next. A window deleted without close() would then destroy that
        still-running worker, which Qt 6 treats as fatal (U-20261017-67, #104).
        """
        super().showEvent(event)
        if not self._drives_requested:
            self._drives_requested = True
            self._drive_timer.start(0)

    def set_recent(self, folders: list[str]) -> None:
        """Show these recently scanned folders (most recent first)."""
        self._recent = folders[:_MAX_RECENT]
        self._fill_recent()

    def refresh_drives(self) -> None:
        """Queue native discovery; repeated requests coalesce while one OS query is active."""
        if self._closed:
            return
        self._drive_timer.stop()
        if self._drive_worker is not None:
            self._drive_refresh_pending = True
            return
        worker = DriveWorker(self)
        self._drive_worker = worker
        worker.ready.connect(lambda rows: self._show_drives(worker, rows))
        worker.failed.connect(lambda reason: not self._closed and self._drives_title.setToolTip(reason))
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._drive_finished(worker), self))
        worker.start()

    def _show_drives(self, worker: DriveWorker, rows: tuple[DriveSnapshot, ...]) -> None:
        if self._closed or worker is not self._drive_worker or worker.cancel.is_set():
            return
        self.drive_rows = rows
        self._drives_title.setToolTip("")
        self._fill_drives()
        self.drives_changed.emit()

    def _drive_finished(self, worker: DriveWorker) -> None:
        self._drive_worker = None
        worker.deleteLater()
        if self._drive_refresh_pending and not self._closed:
            self._drive_refresh_pending = False
            self.refresh_drives()

    def shutdown(self, *, wait: bool = True) -> None:
        """Invalidate replies and join discovery before this page is destroyed."""
        self._closed = True
        self._drive_timer.stop()
        if self._drive_worker is not None:
            self._drive_worker.cancel.set()
            if wait:
                wait_for(self._drive_worker)

    def set_bin_metadata(self, rows: dict[str, TrashUsage]) -> None:
        """Update visible drive labels with copied query results; missing scopes remain unqueried."""
        self._bin_data = dict(rows)
        self._update_bin_labels()

    def set_unit(self, unit: str) -> None:
        """Format cached drive capacities and per-drive bin amounts in the current size unit."""
        self.unit = unit
        self._fill_drives()

    def _update_bin_labels(self) -> None:
        for key, (root, label) in self._bin_labels.items():
            label.setText(bin_caption(root, self._bin_data.get(key), self.unit))

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self._title.setText(tr("welcome_title"))
        self._subtitle.setText(tr("welcome_subtitle"))
        self._choose.setText(tr("welcome_choose"))
        self._choose.setToolTip(tr("action_open_tip"))
        self.scan_all.setText(tr("scan_all_drives"))
        self.scan_all.setToolTip(tr("multi_hint"))
        self._drives_title.setText(tr("welcome_drives"))
        self._overview.setText(tr("action_volumes"))
        self._overview.setToolTip(tr("action_volumes_tip"))
        self._bins.setText(tr("action_bins"))
        self.presets.setText(tr("action_scan_presets"))
        self.bin_refresh.setText(tr("bin_labels_refresh"))
        self.bin_refresh.setToolTip(tr("bin_labels_hint"))
        self._recent_title.setText(tr("welcome_recent"))
        self._places_title.setText(tr("welcome_places"))
        self._tip.setText(tr("welcome_tip"))
        self._workflow.setText(tr("overview_workflow"))
        self._fill_drives()
        self._fill_places()
        self._fill_recent()

    def _decorate(self) -> None:
        emphasise(self._title, 1.8)
        self._subtitle.setWordWrap(True)
        self._choose.setMinimumHeight(44)
        self.scan_all.setMinimumHeight(44)  # both ways to start sit on one line, at one height
        self._choose.setDefault(True)
        self._choose.setProperty("role", "primary")
        self._choose.clicked.connect(self.choose_folder_requested)
        self._tip.setWordWrap(True)
        self._tip.setProperty("role", "caption")
        self._workflow.setWordWrap(True)
        self._workflow.setProperty("role", "caption")
        for label in (self._title, self._subtitle, self._workflow, self._tip):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        for label in (self._drives_title, self._places_title, self._recent_title):
            emphasise(label)

    def _build(self) -> None:
        self._decorate()
        card = QWidget()
        card.setMaximumWidth(920)
        column = QVBoxLayout(card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(self._title)
        column.addWidget(self._subtitle)
        actions = QHBoxLayout()
        actions.addWidget(self._choose, 2)
        actions.addWidget(self.scan_all, 1)
        column.addLayout(actions)
        column.addWidget(self._workflow)
        column.addSpacing(8)
        column.addWidget(self._drives_title)
        column.addLayout(self._drives)
        tools = QHBoxLayout()
        for button in (self._overview, self._bins, self.bin_refresh, self.presets):
            tools.addWidget(button)
        column.addLayout(tools)
        column.addSpacing(8)
        column.addWidget(self._places_title)
        column.addLayout(self._places)
        column.addSpacing(8)
        column.addWidget(self._recent_title)
        column.addLayout(self._recent_box)
        column.addSpacing(8)
        column.addWidget(self._tip)
        content = QWidget()
        outer = QVBoxLayout(content)
        outer.setContentsMargins(24, 32, 24, 24)
        centered = QHBoxLayout()
        centered.addStretch(1)
        centered.addWidget(card, 4)
        centered.addStretch(1)
        outer.addLayout(centered)
        outer.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidget(content)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.addWidget(self.scroll)

    def _fill_drives(self) -> None:
        _clear(self._drives)
        self._bin_labels = {}
        self.drive_cards = []
        previous = self.scan_all
        for index, volume in enumerate(self.drive_rows):
            card = DriveCard(*self._drive_widgets(volume))
            card.bin_label.setToolTip(tr("bin_labels_hint"))
            self._bin_labels[bin_key(volume.root)] = (volume.root, card.bin_label)
            self._drives.addWidget(card, index // _DRIVE_COLUMNS, index % _DRIVE_COLUMNS)
            QWidget.setTabOrder(previous, card.button)
            previous = card.button
            self.drive_cards.append(card)
        for column in range(_DRIVE_COLUMNS):
            self._drives.setColumnStretch(column, 1)
        self._update_bin_labels()

    def _drive_widgets(self, volume: DriveSnapshot) -> tuple[QPushButton, QProgressBar, QLabel]:
        """One drive's scan button, fill bar and free-space text; the scan path stays the native root."""
        root = volume.root
        shown = QDir.toNativeSeparators(root)
        name = volume.name or shown
        button = QPushButton((f"{name}  ({shown})" if name != shown else shown).replace("&", "&&"))
        button.setToolTip(tr("welcome_drive_tip", path=shown))
        button.clicked.connect(lambda _checked=False, path=root: self.scan_requested.emit(path))
        used = volume.total - volume.available
        share = used / volume.total
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setValue(round(1000 * share))
        bar.setTextVisible(False)
        bar.setMaximumHeight(6)
        percent = format_share(share)
        bar.setToolTip(tr("welcome_drive_used", percent=percent))
        bar.setAccessibleName(tr("welcome_drive_used", percent=percent))
        if share >= NEARLY_FULL:
            palette = bar.palette()
            for role in (QPalette.ColorRole.Highlight, QPalette.ColorRole.Accent):
                palette.setColor(role, QColor(_NEARLY_FULL_COLOUR))
            bar.setPalette(palette)
        free = QLabel(tr("welcome_drive_free", free=format_size(volume.available, self.unit),
                         total=format_size(volume.total, self.unit)))
        free.setTextFormat(Qt.TextFormat.PlainText)
        return button, bar, free

    def _fill_places(self) -> None:
        """One card per common folder, scanned on a click; a language change only rewords them.

        Cards are made again only when the places change: replaced widgets wait for the event loop to be
        deleted, and every theme change restyles them meanwhile (238 had piled up across the tests,
        2026-12-12).
        """
        if self._shown_places != self._place_paths:
            self._shown_places = list(self._place_paths)
            _clear(self._places)
            for number, (_key, path, name, tint) in enumerate(self._place_paths):
                tile = IconTile(name, tint, "")
                tile.clicked.connect(lambda _checked=False, target=path: self.scan_requested.emit(target))
                self._places.addWidget(tile, number // _TILE_COLUMNS, number % _TILE_COLUMNS)
            _even_columns(self._places)
        self._places_title.setVisible(bool(self._place_paths))
        for number, (key, path, _name, _tint) in enumerate(self._place_paths):
            tile = self._places.itemAt(number).widget()
            if isinstance(tile, IconTile):
                shown = QDir.toNativeSeparators(path)
                tile.set_texts(tr(key), shown)
                tile.setToolTip(tr("welcome_drive_tip", path=shown))

    def _fill_recent(self) -> None:
        """Recent folders as cards, made again only when the list changes (see ``_fill_places``)."""
        self._recent_title.setVisible(bool(self._recent))
        if self._shown_recent == self._recent:
            for number, folder in enumerate(self._recent):
                tile = self._recent_box.itemAt(number).widget()
                if tile is not None:
                    tile.setToolTip(tr("welcome_drive_tip", path=folder))
            return
        self._shown_recent = list(self._recent)
        _clear(self._recent_box)
        for number, folder in enumerate(self._recent):
            name = os.path.basename(folder.rstrip("\\/")) or folder
            tile = IconTile("folder", FOLDER_TINT, name, folder)
            tile.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            tile.setAccessibleName(folder)
            tile.setToolTip(tr("welcome_drive_tip", path=folder))
            tile.clicked.connect(lambda _checked=False, path=folder: self.scan_requested.emit(path))
            self._recent_box.addWidget(tile, number // _TILE_COLUMNS, number % _TILE_COLUMNS)
        _even_columns(self._recent_box)


class DriveCard(QFrame):
    """One drive as a card: its scan button as the title, free space, usage bar and Recycle Bin caption."""

    def __init__(self, button: QPushButton, bar: QProgressBar, free: QLabel) -> None:
        super().__init__()
        self.setProperty("role", "card")
        self.button, self.bar, self.free = button, bar, free
        button.setProperty("role", "list")  # a left-aligned title that still scans the drive on click
        button.setFlat(True)
        emphasise(button)
        free.setProperty("role", "caption")
        free.setWordWrap(True)
        self.bin_label = QLabel()
        self.bin_label.setWordWrap(True)
        self.bin_label.setTextFormat(Qt.TextFormat.PlainText)
        self.bin_label.setProperty("role", "caption")
        self.badge = Badge("drive", _DRIVE_TINT)
        layout = QGridLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(6)
        layout.addWidget(self.badge, 0, 0, 4, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(button, 0, 1)
        layout.addWidget(free, 1, 1)
        layout.addWidget(bar, 2, 1)
        layout.addWidget(self.bin_label, 3, 1)
        layout.setColumnStretch(1, 1)


class Badge(QWidget):
    """A large icon on a tinted square, beside a card's title."""

    def __init__(self, icon_name: str, tint: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.icon_name, self.tint = icon_name, QColor(tint)
        side = text_scaled(_BADGE)
        self.setFixedSize(QSize(side, side))

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: the tinted square and its icon."""
        painter = QPainter(self)
        paint_badge(painter, self.rect(), self.icon_name, self.tint, enabled=self.isEnabled())
        painter.end()


def _even_columns(grid: QGridLayout) -> None:
    for column in range(_TILE_COLUMNS):
        grid.setColumnStretch(column, 1)


def _clear(layout: QGridLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            # Hidden and detached now: deleteLater alone would leave it drawn at
            # its old place until the event loop runs.
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
