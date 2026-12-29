"""A thumbnail view of the filtered media model with bounded, cancellable thumbnail reads."""

from __future__ import annotations

from collections import OrderedDict
import threading

from PySide6.QtCore import QPersistentModelIndex, QSize, Qt, QThread, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QLabel, QListView, QPushButton, QStyledItemDelegate, QStyleOptionViewItem,
)

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.low_memory import ICON_BYTES_NORMAL
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.media_preview import _Thumbnail
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import after_threads
from je_file_tree.media_properties import properties

_SCROLL_DELAY_MS = 120
_MAX_ICONS = 128
MAX_ICON_BYTES = ICON_BYTES_NORMAL  # decoded thumbnails kept in memory; the oldest go first
_budget = [MAX_ICON_BYTES]  # the current limit; low-memory mode lowers it (``core/low_memory.py``)


def set_icon_budget(limit: int) -> None:
    """Keep at most ``limit`` bytes of decoded thumbnails per gallery from the next thumbnail on."""
    if limit < 1:
        raise ValueError(limit)
    _budget[0] = limit


def icon_budget() -> int:
    """Bytes of decoded thumbnails a gallery keeps."""
    return _budget[0]
_MAX_PENDING = 64
_MAX_VISIBLE = 1024


class _Details(QThread):
    def __init__(self, rows, parent):
        super().__init__(parent)
        self.rows = rows
        self.cancel = threading.Event()
        self.values = []

    def run(self):
        for entry in self.rows:
            if self.cancel.is_set():
                return
            try:
                self.values.append(properties(entry, self.cancel))
            except ArchiveCancelledError:
                return
            except Exception:  # noqa: BLE001 - arbitrary image plugins can reject truncated metadata
                self.values.append({})


class _Tile(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        view = self.parent()
        entry = index.model().row_at(index.row())
        if entry is None:
            return
        option.features |= QStyleOptionViewItem.HasDecoration
        option.icon = view.icon(entry, index)
        option.decorationSize = view.iconSize()
        shape = "×".join(map(str, entry.resolution)) if entry.resolution else "—"
        size = format_size(entry.node.size, index.model().unit)
        name = option.fontMetrics.elidedText(entry.node.name, Qt.ElideMiddle, view.gridSize().width() - 12)
        option.text = f"{name}\n{shape} · {size}"

    def sizeHint(self, option, index):
        return self.parent().gridSize()


class Gallery(QListView):
    """Use the table's row order and selection. Only paint requests can enqueue source reads."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self._icons = OrderedDict()
        self._pending = OrderedDict()
        self._active = None
        self._details = None
        self._dispatch = QTimer(self)
        self._dispatch.setSingleShot(True)
        self._dispatch.timeout.connect(self._next)
        self.setAccessibleName(tr("gallery_grid"))
        self.setModel(dialog.files)
        self.setSelectionModel(dialog.file_table.selectionModel())
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setLayoutMode(QListView.Batched)
        self.setUniformItemSizes(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setItemDelegate(_Tile(self))
        self.setIconSize(QSize(text_scaled(164), text_scaled(100)))
        self.setGridSize(QSize(text_scaled(206), text_scaled(166)))
        self.toggle = QPushButton(tr("gallery_grid"))
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._switch)
        self.info = QPushButton(tr("gallery_details"))
        self.info.clicked.connect(self.inspect)
        self.info.setEnabled(False)
        self.check = QPushButton(tr("cleanup_select_all"))
        self.check.clicked.connect(dialog.file_table.selectAll)
        self.clear_checks = QPushButton(tr("review_deselect_all"))
        self.clear_checks.clicked.connect(dialog.file_table.clearSelection)
        self.clear_thumbnails = QPushButton(tr("gallery_clear_cache"))
        self.clear_thumbnails.setAutoDefault(False)
        self.clear_thumbnails.clicked.connect(self.clear_cache)
        self._icon_bytes: dict = {}
        self.controls = DialogRow(self.toggle, self.info, self.check, self.clear_checks, self.clear_thumbnails)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.caption.hide()
        self.table = dialog.file_table
        self.model().modelAboutToBeReset.connect(self.stop)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._scrolled)
        self.hide()

    def _visible_capacity(self) -> int:
        """Reserve room for a full viewport including partial rows on wide displays."""
        size = self.gridSize()
        area = self.viewport().size()
        columns = area.width() // max(1, size.width()) + 2
        rows = area.height() // max(1, size.height()) + 2
        return min(_MAX_VISIBLE, columns * rows)

    def icon(self, entry, index) -> QIcon:
        """Deduplicate repeated paints. A failed read stays cached until the next model reset."""
        if entry in self._icons:
            self._icons.move_to_end(entry)
            return self._icons[entry]
        # A repaint can arrive after a filter reset but before the cancelled worker finishes.
        if self._active and self._active.entry is entry and not self._active.cancel.is_set():
            return QIcon()
        if self.isVisible() and entry not in self._pending:
            self._pending[entry] = QPersistentModelIndex(index)
            if len(self._pending) > max(_MAX_PENDING, self._visible_capacity()):
                self._pending.popitem(last=False)
            if not self._active and not self._dispatch.isActive():
                self._dispatch.start(0)
        return QIcon()

    def _on_screen(self, index):
        return index.isValid() and self.visualRect(index).intersects(self.viewport().rect())

    def _scrolled(self):
        """Coalesce rapid scrolling without waiting for old thumbnails to decode."""
        if not self.isVisible():
            return
        self._dispatch.start(_SCROLL_DELAY_MS)
        if self._active and not self._on_screen(self._active_index):
            self._active.cancel.set()
        for entry, index in tuple(self._pending.items()):
            if not self._on_screen(index):
                self._pending.pop(entry, None)

    def _next(self):
        if self._dispatch.isActive() or not self.isVisible() or self._active:
            return
        while self._pending:
            entry, self._active_index = self._pending.popitem(last=False)
            if self._on_screen(self._active_index):
                break
        else:
            return
        worker = self._active = _Thumbnail(entry, self)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._ready(worker), self))
        worker.start()

    def _ready(self, worker):
        worker.deleteLater()
        if worker is not self._active:
            return
        self._active = None
        if not worker.cancel.is_set() and self.isVisible():
            icon = QIcon()
            if worker.image is not None:
                icon = QIcon(QPixmap.fromImage(worker.image.scaled(self.iconSize(), Qt.KeepAspectRatio,
                                                                  Qt.SmoothTransformation)))
            self.remember(worker.entry, icon)
            # A global update can immediately requeue the evicted thumbnail forever.
            if self._active_index.isValid():
                self.viewport().update(self.visualRect(self._active_index))
        self._next()

    def remember(self, entry, icon: QIcon) -> None:
        """Keep a thumbnail, dropping the least recently used beyond the count and byte budgets."""
        size = self.iconSize()
        self._icons[entry] = icon
        self._icon_bytes[entry] = 0 if icon.isNull() else size.width() * size.height() * 4
        capacity = max(_MAX_ICONS, self._visible_capacity())
        while self._icons and (len(self._icons) > capacity or sum(self._icon_bytes.values()) > icon_budget()):
            oldest, _icon = self._icons.popitem(last=False)
            self._icon_bytes.pop(oldest, None)
        self._describe_cache()

    def cache_bytes(self) -> int:
        """Bytes of decoded thumbnails held in memory."""
        return sum(self._icon_bytes.values())

    def clear_cache(self) -> None:
        """Forget every decoded thumbnail; visible ones are read again on the next paint."""
        self._icons.clear()
        self._icon_bytes.clear()
        self._describe_cache()
        self.viewport().update()

    def _describe_cache(self) -> None:
        self.clear_thumbnails.setToolTip(tr("gallery_cache", count=format_count(len(self._icons)),
                                            size=format_size(self.cache_bytes()),
                                            limit=format_size(icon_budget())))

    def _switch(self, grid):
        self.toggle.setText(tr("gallery_table" if grid else "gallery_grid"))
        self.table.setVisible(not grid)
        self.setVisible(grid)
        if not grid:
            self.stop()
        target = self if grid else self.table
        target.setFocus()
        if target.currentIndex().isValid():
            target.scrollTo(target.currentIndex())

    def selection_changed(self, count):
        """Prevent earlier comparisons from being shown for the new selection."""
        if self._details:
            self._details.cancel.set()
        self.caption.hide()
        self.info.setEnabled(count in (1, 2) and not self._details)

    def inspect(self):
        """Read properties for one item or compare two selected items."""
        model = self.model()
        rows = [model.row_at(row) for row in model.selected_rows(self.selectionModel())]
        if len(rows) not in (1, 2) or self._details:
            return
        self.info.setEnabled(False)
        self.caption.setText(tr("preview_reading"))
        self.caption.show()
        worker = self._details = _Details(rows, self)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._show_properties(worker), self))
        worker.start()

    def _show_properties(self, worker):
        worker.deleteLater()
        self._details = None
        self.info.setEnabled(len(self.model().selected_rows(self.selectionModel())) in (1, 2))
        if worker.cancel.is_set():
            return
        lines = []
        for entry, values in zip(worker.rows, worker.values, strict=True):
            details = " · ".join(f"{tr('property_' + key)} {value}" for key, value in values.items())
            lines.append(f"{entry.node.name} — {details or tr('preview_failed')}")
        self.caption.setText("\n".join(lines))

    def stop(self, *, wait=False):
        """Invalidate all replies on re-filter or close, even when a replacement shares the filename."""
        self._dispatch.stop()
        self._pending.clear()
        self._icons.clear()
        self._icon_bytes.clear()
        self.caption.hide()
        for worker in (self._active, self._details):
            if worker:
                worker.cancel.set()
                if wait:
                    wait_for(worker)
