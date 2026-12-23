"""Where the space of a drive went that is in no file: read-only figures, each with Windows' own tool for it."""

from __future__ import annotations

from collections.abc import Callable
import threading

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import QDialogButtonBox, QGridLayout, QLabel, QMessageBox, QPushButton, QWidget

from je_file_tree.core.capacity import CapacityLedger
from je_file_tree.core.formatting import format_change, format_count, format_size
from je_file_tree.core.hidden_space import (
    COMPONENT_STORE, HIBERNATION, NEEDS_RIGHTS, PAGE_FILES, RESERVED, RESTORE_POINTS, HiddenSpace, SpaceItem, explain,
)
from je_file_tree.core.node import Node
from je_file_tree.gui.dialog_cards import dialog_body
from je_file_tree.gui.elevation import is_elevated
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.system_files import open_system_tool
from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog, queue_worker

Provider = Callable[..., HiddenSpace | None]

# The Windows tool for each item (``system_files.open_system_tool``). The others have none: they cannot be cleaned.
_TOOLS = {RESTORE_POINTS: "restore", RESERVED: "storage", COMPONENT_STORE: "cleanup", HIBERNATION: "power",
          PAGE_FILES: "memory"}


class HiddenSpaceWorker(QThread):
    """Read the figures outside the GUI thread; the slot keeps whole-tree walks one at a time."""

    ready = Signal(object)

    def __init__(self, provider: Provider, root: Node, ledger: CapacityLedger, parent: QWidget) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()
        self._provider, self._root, self._ledger = provider, root, ledger

    def run(self) -> None:
        """Emit the figures unless they were canceled."""
        with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
            if not admitted:
                return
            space = self._provider(self._root, self._ledger, administrator=is_elevated(), cancel=self.cancel)
        if space is not None and not self.cancel.is_set():
            self.ready.emit(space)


class HiddenSpaceDialog(WorkerDialog):
    """List each source with its size or why it is unknown, then what stays unexplained; changes nothing."""

    def __init__(self, root: Node, ledger: CapacityLedger, unit: str, parent: QWidget | None = None,
                 provider: Provider = explain) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("hidden_title", drive=root.path or ""))
        fit_window(self, 680, 640)
        self._closed = False
        self._unit = unit
        self.space: HiddenSpace | None = None
        self.sizes: dict[str, QLabel] = {}
        self.hints: dict[str, QLabel] = {}
        self.tools: dict[str, QPushButton] = {}
        self.summary = self._text(tr("hidden_reading"))
        self._grid = QGridLayout()
        self._grid.setColumnStretch(0, 1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText(tr("budget_close"))
        close.rejected.connect(self.reject)
        layout = dialog_body(self)
        layout.addWidget(self.summary)
        layout.addLayout(self._grid)
        layout.addWidget(self._text(tr("hidden_read_only"), caption=True))
        layout.addStretch(1)
        layout.addWidget(close)
        self.worker = HiddenSpaceWorker(provider, root, ledger, self)
        self.worker.ready.connect(self._show)
        queue_worker(self.worker, lambda: not self._closed and not self.worker.cancel.is_set(), self)

    @staticmethod
    def _text(text: str, *, caption: bool = False) -> QLabel:
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setWordWrap(True)
        if caption:
            label.setProperty("role", "caption")
        return label

    def _show(self, space: HiddenSpace) -> None:
        if self._closed or self.space is not None:
            return
        self.space = space
        self.summary.setText(tr("hidden_summary", used=self._size(space.used), files=self._size(space.files),
                                difference=self._size(space.difference)))
        self._heading("hidden_outside")
        for item in space.outside:
            self._item(item)
        self._row("rest", self._size(space.rest), self._rest_hint(space))
        if space.inside:
            self._heading("hidden_inside")
            for item in space.inside:
                self._item(item)

    def _size(self, size: int) -> str:
        return format_size(size, self._unit) if size >= 0 else format_change(size, self._unit)

    def _heading(self, key: str) -> None:
        heading = self._text(tr(key))
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        heading.setContentsMargins(0, text_scaled(12), 0, text_scaled(2))
        self._grid.addWidget(heading, self._grid.rowCount(), 0, 1, 2)

    def _item(self, item: SpaceItem) -> None:
        if item.size is None:
            hint = (tr("hidden_needs_rights", action=tr("action_elevate")) if item.problem == NEEDS_RIGHTS
                    else tr("hidden_unavailable"))
            self._row(item.key, tr("size_unknown"), hint, _TOOLS.get(item.key))
            return
        self._row(item.key, self._size(item.size),
                  tr(f"hidden_{item.key}_hint", count=format_count(item.count or 0),
                     listed=self._size(item.listed or 0)), _TOOLS.get(item.key))

    def _row(self, key: str, size: str, hint: str, tool: str | None = None) -> None:
        row = self._grid.rowCount()
        name = self._text(tr(f"hidden_{key}"))
        amount = self._text(size)
        amount.setWordWrap(False)
        amount.setAccessibleName(f"{name.text()}: {size}")
        self._grid.addWidget(name, row, 0)
        self._grid.addWidget(amount, row, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.sizes[key], self.hints[key] = amount, self._text(hint, caption=True)
        self._grid.addWidget(self.hints[key], row + 1, 0, 1, 2)
        if tool is not None:
            button = QPushButton(tr(f"system_tool_{tool}"))
            button.setProperty("role", "link")
            button.setAutoDefault(False)
            button.clicked.connect(lambda _checked=False: self._open(tool))
            self._grid.addWidget(button, row + 2, 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
            self.tools[key] = button

    def _rest_hint(self, space: HiddenSpace) -> str:
        parts = [tr("hidden_rest_hint")]
        if any(item.size is None for item in space.outside):
            parts.append(tr("hidden_rest_unknown"))
        if space.unread:
            parts.append(tr("hidden_rest_unread", count=format_count(space.unread)))
        return " ".join(parts)

    def _open(self, tool: str) -> None:
        if not open_system_tool(tool, ""):
            QMessageBox.warning(self, self.windowTitle(), tr("system_tool_failed"))

    def shutdown(self, *, wait: bool = True) -> None:
        """Cancel the reading and, when asked, join it before the dialog goes away."""
        self._closed = True
        self.worker.cancel.set()
        if wait:
            wait_for(self.worker)

    def done(self, result: int) -> None:
        """Qt: ignore a late reply and join before closing."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
