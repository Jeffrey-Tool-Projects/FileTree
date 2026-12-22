"""The first page, laid out like a file manager's start page: drives and common places as cards with
large icons, then the recently scanned folders; any of them is scanned in one click."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import json
import os
import sys
import threading
import time

from PySide6.QtCore import QDir, QSettings, QSize, QStandardPaths, QStorageInfo, QTimer, Qt, Signal, QThread
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPaintEvent, QPalette, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_share, format_size
from je_file_tree.core.recurring import RecurringProposal
from je_file_tree.core.disks import physical_disks
from je_file_tree.core.storage_kind import storage_kind
from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.background_settings import configuration, volume_reserve, volume_token
from je_file_tree.gui.bin_labels import bin_caption, bin_key
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS
from je_file_tree.gui.cards import paint_badge
from je_file_tree.gui.entry_tiles import FOLDER_TINT
from je_file_tree.gui.home_dashboard import GrowthPanel, HomeLayoutDialog, LAYOUT_KEY, Layout, read_layout, reflow_grid
from je_file_tree.gui.icon_tile import IconTile
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.locale_font import DISPLAY, emphasise
from je_file_tree.gui.result_highlights import ElidedButton
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.worker_lifecycle import after_threads

_MAX_RECENT = 6
_HOME_WIDTH = 1120
_SHORTCUTS = (
    ("smart_cleanup", "cleanup", semantic.CLEANUP),
    ("tab_largest", "largest", semantic.LARGEST),
    ("tab_duplicates", "search", semantic.DUPLICATES),
    ("action_media_distribution", "image", semantic.MEDIA),
)

_DRIVE_COLUMNS = 2
_NEARLY_FULL_COLOUR = semantic.DANGER  # readable on light and dark surfaces
_TILE_COLUMNS = 4
_DRIVE_TINT = semantic.DRIVE
_BADGE = 44
# Common places: (translation key, standard location, icon, tint). Tints follow the file-type colours of
# what usually lives there, so Pictures here is the colour of pictures in the charts.
_PLACES = (
    ("place_home", QStandardPaths.StandardLocation.HomeLocation, "home", FOLDER_TINT),
    ("place_desktop", QStandardPaths.StandardLocation.DesktopLocation, "desktop", semantic.DESKTOP),
    ("place_documents", QStandardPaths.StandardLocation.DocumentsLocation, "document", "documents"),
    ("place_downloads", QStandardPaths.StandardLocation.DownloadLocation, "download", semantic.DOWNLOADS),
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
    kind: str = "unknown"
    volume_id: str = ""


@dataclass(frozen=True, slots=True)
class OpenReview:
    """A navigation target. The dashboard holds no scanned tree or deletion selection."""

    tab: int
    path: str
    count: int
    size: int


class DriveWorker(QThread):
    """Discover native volumes on a cancellable worker, publishing copied values only."""

    ready = Signal(object)
    identified = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()

    def run(self) -> None:
        """An in-progress OS query remains owned; canceled results never refresh the UI."""
        try:
            rows, sources = [], []
            for volume in drives():
                if self.cancel.is_set():
                    return
                rows.append(DriveSnapshot(volume.rootPath(), volume.displayName(),
                                          volume.bytesTotal(), volume.bytesAvailable(), volume_id=volume_token(volume)))
                sources.append(volume)
            if not self.cancel.is_set():
                self.ready.emit(tuple(rows))
                self._identify(sources)
        except (OSError, ValueError) as error:
            if not self.cancel.is_set():
                self.failed.emit(str(error))

    def _identify(self, sources: list[QStorageInfo]) -> None:
        kinds = {}
        for volume in sources:
            if self.cancel.is_set():
                return
            root = volume.rootPath()
            filesystem = bytes(volume.fileSystemType()).decode("ascii", "replace")
            kinds[root] = storage_kind(root, filesystem=filesystem)
        if sys.platform == "darwin" and "unknown" in kinds.values() and not self.cancel.is_set():
            survey = physical_disks(cancel=self.cancel)
            if survey:
                for disk in survey.disks:
                    for partition in disk.partitions:
                        for mount in partition.mounts:
                            if kinds.get(mount) == "unknown":
                                kinds[mount] = "usb" if disk.bus.upper() == "USB" else disk.media
        if kinds and not self.cancel.is_set():
            self.identified.emit(kinds)


class WelcomePage(QWidget):
    """A big "choose a folder" button, one button per drive, and the recently scanned folders."""

    choose_folder_requested = Signal()
    shortcut_requested = Signal(str)
    scan_requested = Signal(str)
    scan_all_requested = Signal()
    overview_requested = Signal()
    bins_requested = Signal()
    presets_requested = Signal()
    bin_refresh_requested = Signal()
    drives_changed = Signal()
    review_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None, *, settings: QSettings | None = None) -> None:
        super().__init__(parent)
        self._dashboard(settings)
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
        self.bin_refresh = QPushButton()  # kept for its enabled state; Refresh at the top now does this too
        self.bin_refresh.clicked.connect(self.bin_refresh_requested)
        # Drive overview, Recycle Bins and Scan presets wait in one menu under the drives instead of a row of
        # four buttons (UI plan #312); the buttons stay as the menu's source of texts and enabled states.
        self.drive_tools = QToolButton()
        self.drive_tools.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.drive_tools.setMenu(QMenu(self.drive_tools))
        self.drive_tools.menu().aboutToShow.connect(self._fill_drive_tools)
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
        text_size_controller().changed.connect(self._fit_text)
        self._drive_timer = QTimer(self)
        self._drive_timer.setSingleShot(True)
        self._drive_timer.timeout.connect(self.refresh_drives)
        self._drives_requested = False  # discovery starts when the page is first shown (showEvent)

    def _dashboard(self, settings: QSettings | None) -> None:
        self.settings = settings
        self.guide = QPushButton()
        self.guide.setCheckable(True)
        self.guide_text = QLabel()
        self.guide_text.setWordWrap(True)
        self.guide_text.setProperty("role", "card")
        self.guide_text.setMargin(8)
        self.guide.toggled.connect(self._show_guide)
        self.guide.clicked.connect(self._save_guide)
        self._active_scans = 0
        self.activity = QLabel()
        self.activity.setWordWrap(True)
        self.activity.setProperty("role", "caption")
        self._shortcut_label = QLabel()
        self._shortcut_label.setWordWrap(True)
        emphasise(self._shortcut_label)
        self._shortcuts = QGridLayout()
        self.shortcuts: dict[str, IconTile] = {}
        for column, (key, icon, tint) in enumerate(_SHORTCUTS):
            button = IconTile(icon, tint, "")
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda _checked=False, name=key: self.shortcut_requested.emit(name))
            self.shortcuts[key] = button
            self._shortcuts.addWidget(button, 0, column)
        self.pin = QPushButton()
        self.pin.clicked.connect(self._pin_folder)
        self._pinned = QVBoxLayout()
        self._pins: list[str] = []
        self._tools = QGridLayout()
        self._drive_columns = _DRIVE_COLUMNS
        self._tile_columns = _TILE_COLUMNS
        self.customize = QPushButton()
        self.customize.clicked.connect(self._customize)
        self.refresh = QPushButton()
        self.refresh.clicked.connect(self._refresh)
        self.sections: dict[str, QWidget] = {}
        self._sections = QVBoxLayout()
        self.growth = GrowthPanel(settings)
        self.growth.scan_requested.connect(self.scan_requested)
        self.review = IconTile("cleanup", semantic.REVIEW, "")
        self.open_reviews: tuple[OpenReview, ...] = ()
        self.review_tiles: list[IconTile] = []
        self._review_box = QWidget()
        self._review_layout = QVBoxLayout(self._review_box)
        self._review_layout.setContentsMargins(0, 0, 0, 0)
        self._review_layout.addWidget(self.review)
        self._proposals: Callable[[], tuple[RecurringProposal, ...]] | None = None
        self._review_timer = QTimer(self)
        self._review_timer.setInterval(30000)
        self._review_timer.timeout.connect(self._update_proposals)

    def showEvent(self, event: QShowEvent) -> None:
        """Qt: query drives once the page is first visible.

        Not from the constructor: a window that is never shown must not start a native worker later,
        from whatever event loop runs next. A window deleted without close() would then destroy that
        still-running worker, which Qt 6 treats as fatal (U-20261017-67, #104).
        """
        super().showEvent(event)
        if self._closed:
            return
        if self.settings is not None:
            self._apply_layout(read_layout(self.settings))
            self._read_pins()
        self._sync_guide()
        self._update_proposals()
        if self._proposals:
            self._review_timer.start()
        self.growth.refresh()
        if not self._drives_requested:
            self._drives_requested = True
            self._drive_timer.start(0)

    def hideEvent(self, event: QHideEvent) -> None:
        self._review_timer.stop()
        super().hideEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._reflow()

    def _fit_text(self) -> None:
        self._card.setMaximumWidth(text_scaled(_HOME_WIDTH))
        for card in self.drive_cards:
            card.badge.fit()
        self._reflow()

    def _reflow(self) -> None:
        width = min(self._card.maximumWidth(), max(1, self.width() - 70))
        tile_width = text_scaled(238) + self._shortcuts.horizontalSpacing()
        reflow_grid(self._shortcuts, next((n for n in (4, 2) if n * tile_width <= width), 1), 4)
        tools_width = sum(b.sizeHint().width() for b in (self.guide, self.pin, self.refresh, self.customize))
        tools_width += 3 * self._header_tools.spacing()
        self._header_tools.setDirection(_direction(tools_width, width))
        self._header.setDirection(_direction(tools_width + text_scaled(300), width))
        self._actions.setDirection(_direction(
            self._choose.sizeHint().width() + self.scan_all.sizeHint().width() + self._actions.spacing(), width))
        self.growth.fit(width)
        drive_columns = _DRIVE_COLUMNS if width >= text_scaled(600) else 1
        if drive_columns != self._drive_columns:
            self._drive_columns = drive_columns
            reflow_grid(self._drives, drive_columns, _DRIVE_COLUMNS)
        tile_columns = min(_TILE_COLUMNS, max(1, width // text_scaled(192)))
        if tile_columns != self._tile_columns:
            self._tile_columns = tile_columns
            for grid in (self._places, self._recent_box):
                reflow_grid(grid, tile_columns, _TILE_COLUMNS)
        # Refresh the scroll area's cached minimum before it sizes the resized grid.
        for section in self.sections.values():
            section.updateGeometry()
        self._card.updateGeometry()

    def bind_proposals(self, reports: Callable[[], tuple[RecurringProposal, ...]], show: Callable[[], None]) -> None:
        """Show dated observations only. The original review flow checks each proposal before use."""
        self._proposals = reports
        self.review.clicked.connect(show)
        self._update_proposals()
        if self.isVisible():
            self._review_timer.start()

    def _update_proposals(self) -> None:
        now = time.time()
        reports = self._proposals() if self._proposals else ()
        counts = [report.baseline.candidate_count for report in reports
                  if report.context.prepared_at <= now < report.context.expires_at and report.baseline.candidates]
        caption = (tr("dash_pending", count=format_count(sum(counts)), roots=format_count(len(counts)))
                   if counts else tr("dash_wait"))
        self.review.set_texts(tr("dash_review"), caption)
        self.review.setToolTip(tr("action_recurring_tip"))
        self.review.setEnabled(self._proposals is not None)

    def _sync_guide(self) -> None:
        visible = False  # the subtitle and the three steps already say this; the button shows it on request
        if self.settings is not None:
            visible = self.settings.value("home/guide", visible, type=bool)
        self.guide.setChecked(visible)
        self._show_guide(visible)

    def _show_guide(self, visible: bool) -> None:
        """The steps and what they do, together: only for those who ask."""
        self.guide_text.setVisible(visible)
        self._workflow.setVisible(visible)

    def _save_guide(self, checked: bool) -> None:
        if self.settings is not None:
            self.settings.setValue("home/guide", checked)

    def set_open_reviews(self, rows: tuple[OpenReview, ...], active: int = 0) -> None:
        """Link to the suggestions in open tabs. No item is preselected or approved."""
        self.open_reviews = rows
        self._active_scans = active
        self.activity.setText(tr("home_activity", active=format_count(active), reviews=format_count(len(rows))))
        self.activity.setVisible(bool(active or rows))
        while len(self.review_tiles) > len(rows):
            tile = self.review_tiles.pop()
            self._review_layout.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
        for index, row in enumerate(rows):
            if index == len(self.review_tiles):
                tile = IconTile("cleanup", semantic.REVIEW, "")
                tile.clicked.connect(lambda _checked=False, i=index: self.review_requested.emit(self.open_reviews[i]))
                self.review_tiles.append(tile)
                self._review_layout.insertWidget(index, tile)
            tile = self.review_tiles[index]
            caption = tr("highlights_cleanup", count=format_count(row.count), size=format_size(row.size, self.unit))
            tile.set_texts(row.path, caption)
            tile.setToolTip(f"{row.path}\n{caption}\n{tr('highlights_cleanup_hint')}")

    def _refresh(self) -> None:
        self.refresh_drives()
        self.growth.refresh()
        self._update_proposals()
        if self.bin_refresh.isEnabled():  # one Refresh for the page, Recycle Bin totals included
            self.bin_refresh_requested.emit()

    def _fill_drive_tools(self) -> None:
        menu = self.drive_tools.menu()
        menu.clear()
        for button in (self._overview, self._bins, self.presets):
            action = menu.addAction(button.text())
            action.setEnabled(button.isEnabled())
            action.setToolTip(button.toolTip())
            action.triggered.connect(button.click)

    def _customize(self) -> None:
        dialog = HomeLayoutDialog(self.section_order, self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                choices = dialog.choices()
                if self.settings is not None:
                    self.settings.setValue(LAYOUT_KEY, json.dumps(choices))
                self._apply_layout(choices)
                self.growth.refresh()
        finally:
            dialog.deleteLater()

    def _apply_layout(self, order: Layout) -> None:
        self.section_order = order
        for position, (key, visible) in enumerate(order):
            section = self.sections[key]
            if self._sections.indexOf(section) != position:
                self._sections.insertWidget(position, section)
            section.setVisible(visible)

    def _read_pins(self, *, draw: bool = True) -> None:
        if self.settings is not None:
            values = self.settings.value("home/pins", [])
            if isinstance(values, str):
                values = [values]
            if not isinstance(values, list):
                values = []
            self._pins = [v for v in values if isinstance(v, str) and os.path.isabs(v) and "\0" not in v]
        if draw:
            self._draw_pins()

    def _pin_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("home_pin"))
        if folder:
            self._edit_pin(folder, add=True)

    def _edit_pin(self, folder: str, *, add: bool) -> None:
        self._read_pins(draw=False)
        key = os.path.normcase(os.path.normpath(folder))
        self._pins = [v for v in self._pins if os.path.normcase(os.path.normpath(v)) != key]
        if add:
            self._pins.insert(0, folder)
        if self.settings is not None:
            self.settings.setValue("home/pins", self._pins)
        self._draw_pins()

    def _draw_pins(self) -> None:
        while self._pinned.count():
            old = self._pinned.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for path in self._pins:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            scan = IconTile("folder", FOLDER_TINT, os.path.basename(path) or path, path, compact=True)
            scan.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            scan.setToolTip(path)
            scan.clicked.connect(lambda _checked=False, folder=path: self.scan_requested.emit(folder))
            unpin = QPushButton(tr("home_unpin"))
            unpin.setAccessibleName(f"{tr('home_unpin')} {path}")
            unpin.clicked.connect(lambda _checked=False, folder=path: self._edit_pin(folder, add=False))
            layout.addWidget(scan, 1)
            layout.addWidget(unpin)
            self._pinned.addWidget(row)

    def set_recent(self, folders: list[str]) -> None:
        """Show these recently scanned folders (most recent first)."""
        self._recent = folders[:_MAX_RECENT]
        self._fill_recent()
        self.growth.roots = tuple(self._recent)
        self.growth.refresh()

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
        worker.identified.connect(lambda kinds: self._show_kinds(worker, kinds))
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

    def _show_kinds(self, worker: DriveWorker, kinds: dict[str, str]) -> None:
        if self._closed or worker is not self._drive_worker or worker.cancel.is_set() or self._drive_refresh_pending:
            return
        self.drive_rows = tuple(replace(row, kind=kinds.get(row.root, "unknown")) for row in self.drive_rows)
        for card, row in zip(self.drive_cards, self.drive_rows, strict=True):
            _drive_title(card.button, row)

    def _drive_finished(self, worker: DriveWorker) -> None:
        self._drive_worker = None
        worker.deleteLater()
        if self._drive_refresh_pending and not self._closed:
            self._drive_refresh_pending = False
            self.refresh_drives()

    def shutdown(self, *, wait: bool = True) -> None:
        """Invalidate replies and join discovery before this page is destroyed."""
        self._closed = True
        self._review_timer.stop()
        self.growth.shutdown(wait=wait)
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
        self.growth.retranslate(unit)
        self.set_open_reviews(self.open_reviews, self._active_scans)

    def _update_bin_labels(self) -> None:
        for key, (root, label) in self._bin_labels.items():
            usage = self._bin_data.get(key)
            label.setText(bin_caption(root, usage, self.unit))
            label.setVisible(usage is not None)  # "not queried" on every card said nothing (UI plan #312)

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self._title.setText(tr("welcome_title"))
        self._subtitle.setText(tr("welcome_subtitle"))
        self.guide.setText(tr("home_guide"))
        self.guide_text.setText(tr("home_guide_text"))
        self._sync_guide()
        self._shortcut_label.setText(tr("home_shortcuts"))
        for key, button in self.shortcuts.items():
            button.set_texts(tr(key).rstrip("…"))
            button.setToolTip(tr("home_shortcuts") + " — " + tr(key))
        self.pin.setText(tr("home_pin"))
        self._read_pins()
        self.refresh.setText(tr("disks_refresh"))
        self.customize.setText(tr("dash_layout"))
        self.growth.retranslate(self.unit)
        self._update_proposals()
        self.set_open_reviews(self.open_reviews, self._active_scans)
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
        self.drive_tools.setText(tr("home_drive_tools"))
        self.drive_tools.setAccessibleName(tr("home_drive_tools"))
        self.refresh.setToolTip(tr("home_refresh_tip"))
        self._recent_title.setText(tr("welcome_recent"))
        self._places_title.setText(tr("welcome_places"))
        self._tip.setText(tr("welcome_tip"))
        self._workflow.setText(tr("overview_workflow"))
        self._fill_drives()
        self._fill_places()
        self._fill_recent()
        if self.isVisible():
            self._reflow()

    def _decorate(self) -> None:
        emphasise(self._title, DISPLAY)
        self._subtitle.setWordWrap(True)
        for button in (self._choose, self.scan_all):  # both ways to start sit on one line, at one height
            button.setMinimumHeight(40)
        for button in (self.guide, self.pin, self.refresh, self.customize):
            button.setProperty("role", "quiet")  # the page's own settings step back behind the two ways to start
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
        self._card = card = QWidget()
        card.setMaximumWidth(text_scaled(_HOME_WIDTH))
        column = QVBoxLayout(card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self._header = QHBoxLayout()
        self._header_tools = QHBoxLayout()
        for button in (self.guide, self.pin, self.refresh, self.customize):
            self._header_tools.addWidget(button)
        self._header.addWidget(self._title, 1)
        self._header.addLayout(self._header_tools)
        column.addLayout(self._header)
        for widget in (self._subtitle, self.guide_text, self._workflow, self.activity):
            column.addWidget(widget)
        self._actions = QHBoxLayout()
        self._actions.addWidget(self._choose)
        self._actions.addWidget(self.scan_all)
        self._actions.addStretch(1)
        column.addLayout(self._actions)
        column.addWidget(self._shortcut_label)
        column.addLayout(self._shortcuts)
        column.addLayout(self._pinned)
        column.addLayout(self._sections)
        self._section("welcome_drives", self._drives_title, self._drives)
        self.sections["welcome_drives"].layout().addLayout(self._tools)
        # Kept as the menu's source and out of every layout: they need the page as parent, or they are
        # parentless widgets Python may delete on whichever thread collects them (Windows heap corruption on
        # CI, 2026-12-20).
        for button in (self._overview, self._bins, self.presets, self.bin_refresh):
            button.setParent(self)
            button.hide()
        self._tools.addWidget(self.drive_tools, 0, 0, Qt.AlignmentFlag.AlignLeft)
        self._section("welcome_places", self._places_title, self._places)
        self._section("welcome_recent", self._recent_title, self._recent_box)
        self.sections["dash_growth"] = self.growth
        self.sections["dash_review"] = self._review_box
        self._apply_layout(read_layout(self.settings))
        column.addSpacing(8)
        column.addWidget(self._tip)
        content = QWidget()
        outer = QVBoxLayout(content)
        outer.setContentsMargins(24, 32, 24, 24)
        centered = QHBoxLayout()
        centered.addStretch()
        centered.addWidget(card, 1)
        centered.addStretch()
        outer.addLayout(centered)
        outer.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidget(content)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.addWidget(self.scroll)

    def _section(self, key: str, title: QLabel, grid: QGridLayout) -> None:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(title)
        column.addLayout(grid)
        self.sections[key] = box

    def _fill_drives(self) -> None:
        _clear(self._drives)
        self._bin_labels = {}
        self.drive_cards = []
        try:
            threshold = configuration(self.settings).threshold if self.settings is not None else 10
        except ValueError:
            threshold = 10
        previous = self.scan_all
        for shortcut in self.shortcuts.values():
            QWidget.setTabOrder(previous, shortcut)
            previous = shortcut
        for index, volume in enumerate(self.drive_rows):
            limit = volume_reserve(self.settings, volume.volume_id) or threshold
            card = DriveCard(*self._drive_widgets(volume, limit))
            card.bin_label.setToolTip(tr("bin_labels_hint"))
            self._bin_labels[bin_key(volume.root)] = (volume.root, card.bin_label)
            self._drives.addWidget(card, index // self._drive_columns, index % self._drive_columns)
            QWidget.setTabOrder(previous, card.button)
            previous = card.button
            self.drive_cards.append(card)
        QWidget.setTabOrder(previous, self.drive_tools)
        for column in range(self._drive_columns):
            self._drives.setColumnStretch(column, 1)
        self._update_bin_labels()

    def _drive_widgets(self, volume: DriveSnapshot, threshold: int) -> tuple[QPushButton, QProgressBar, QLabel, QLabel]:
        """One drive's scan button, fill bar and free-space text; the scan path stays the native root."""
        root = volume.root
        button = ElidedButton()
        _drive_title(button, volume)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.clicked.connect(lambda _checked=False, path=root: self.scan_requested.emit(path))
        known = 0 <= volume.available <= volume.total and volume.total > 0
        share = (volume.total - volume.available) / volume.total if known else 0
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setValue(round(1000 * share))
        bar.setTextVisible(False)
        bar.setMaximumHeight(6)
        percent = format_share(share)
        usage = tr("welcome_drive_used", percent=percent) if known else tr("dash_space_unknown")
        bar.setToolTip(usage)
        bar.setAccessibleName(usage)
        low = known and volume.available * 100 < volume.total * threshold
        caption = QLabel(tr("dash_low", percent=percent) if low else usage)
        caption.setWordWrap(True)
        if not known:
            bar.hide()
            caption.hide()
        if low:
            emphasise(caption)
            palette = bar.palette()
            for role in (QPalette.ColorRole.Highlight, QPalette.ColorRole.Accent):
                palette.setColor(role, QColor(_NEARLY_FULL_COLOUR))
            bar.setPalette(palette)
        free = QLabel(tr("welcome_drive_free", free=format_size(volume.available, self.unit),
                         total=format_size(volume.total, self.unit)) if known else tr("dash_space_unknown"))
        free.setTextFormat(Qt.TextFormat.PlainText)
        return button, bar, free, caption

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
                tile = IconTile(name, tint, "", compact=True)
                tile.clicked.connect(lambda _checked=False, target=path: self.scan_requested.emit(target))
                self._places.addWidget(tile, number // self._tile_columns, number % self._tile_columns)
            reflow_grid(self._places, self._tile_columns, _TILE_COLUMNS)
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
            tile = IconTile("folder", FOLDER_TINT, name, folder, compact=True)
            tile.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            tile.setAccessibleName(folder)
            tile.setToolTip(tr("welcome_drive_tip", path=folder))
            tile.clicked.connect(lambda _checked=False, path=folder: self.scan_requested.emit(path))
            self._recent_box.addWidget(tile, number // self._tile_columns, number % self._tile_columns)
        reflow_grid(self._recent_box, self._tile_columns, _TILE_COLUMNS)


def _drive_title(button: QPushButton, volume: DriveSnapshot) -> None:
    shown = QDir.toNativeSeparators(volume.root)
    name = volume.name or shown
    title = f"{name}  ({shown})" if name != shown else shown
    labels = {"nvme": "NVMe", "ssd": "SSD", "hdd": "HDD", "usb": "USB",
              "network": tr("home_network"), "removable": tr("home_removable")}
    if label := labels.get(volume.kind):
        title = f"{label}  ·  {title}"
    button.setText(title.replace("&", "&&"))
    button.setAccessibleName(title)
    button.setToolTip(tr("welcome_drive_tip", path=title))


class DriveCard(QFrame):
    """One drive as a card: its scan button as the title, free space, usage bar and Recycle Bin caption."""

    def __init__(self, button: QPushButton, bar: QProgressBar, free: QLabel, usage: QLabel) -> None:
        super().__init__()
        self.setProperty("role", "card")
        self.button, self.bar, self.free = button, bar, free
        button.setProperty("role", "heading")  # the card's title, which still scans the drive on click
        button.setFlat(True)
        emphasise(button)
        free.setProperty("role", "caption")
        free.setWordWrap(True)
        self.bin_label = QLabel()
        self.bin_label.setWordWrap(True)
        self.bin_label.setTextFormat(Qt.TextFormat.PlainText)
        self.bin_label.setProperty("role", "caption")
        self.badge = Badge("drive", _DRIVE_TINT)
        self.usage = usage
        layout = QGridLayout(self)
        layout.setContentsMargins(12, 8, 14, 10)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(4)
        layout.addWidget(self.badge, 0, 0, 4, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(button, 0, 1, 1, 2)
        layout.addWidget(bar, 1, 1, 1, 2)
        layout.addWidget(free, 2, 1)  # what is left at the left, how full it is at the right end of the bar
        layout.addWidget(self.usage, 2, 2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.bin_label, 3, 1, 1, 2)
        layout.setColumnStretch(1, 1)


class Badge(QWidget):
    """A large icon on a tinted square, beside a card's title."""

    def __init__(self, icon_name: str, tint: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.icon_name, self.tint = icon_name, QColor(tint)
        self.fit()

    def fit(self) -> None:
        side = text_scaled(_BADGE)
        self.setFixedSize(QSize(side, side))

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: the tinted square and its icon."""
        painter = QPainter(self)
        paint_badge(painter, self.rect(), self.icon_name, self.tint, enabled=self.isEnabled())
        painter.end()


def _direction(needed: int, width: int) -> QHBoxLayout.Direction:
    return QHBoxLayout.Direction.TopToBottom if needed > width else QHBoxLayout.Direction.LeftToRight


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
