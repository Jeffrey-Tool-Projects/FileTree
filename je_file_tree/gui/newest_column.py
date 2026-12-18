"""Fill the folder tree's *Newest change inside* column on a worker, only while the column is shown.

``core.newest.newest_inside`` walks the whole tree, so it never runs on the GUI thread. The column
starts empty for folders; a ``NewestWorker`` computes the mapping and the model shows it. It is
computed again when the shown tree changes (a new scan, a rescan, a removal): a cheap fingerprint of
the root's totals tells a real change from a mere re-sort. Nothing runs while a scan is still filling
the tree in, nor while the column is hidden.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtWidgets import QTreeView

from je_file_tree.core.newest import newest_inside
from je_file_tree.core.node import Node
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tree_model import NEWEST, FolderTreeModel

_SETTLE_MS = 300  # let a burst of changes (a batch removal, a live refresh) finish before walking the tree


def _fingerprint(root: Node) -> tuple[int, int, int, int, float]:
    return id(root), root.size, root.file_count, root.dir_count, root.modified


class NewestWorker(QThread):
    """One pass of ``newest_inside`` over ``root``; ``ready(root, mapping)`` unless cancelled."""

    ready = Signal(object, object)

    def __init__(self, root: Node, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.root, self.cancel = root, threading.Event()

    def run(self) -> None:
        """Thread body."""
        newest = newest_inside(self.root, self.cancel)
        if newest is not None and not self.cancel.is_set():
            self.ready.emit(self.root, newest)


class NewestColumn(QObject):
    """Keeps the model's newest-change mapping current for ``views`` while ``NEWEST`` is visible."""

    def __init__(self, model: FolderTreeModel, views: list[QTreeView], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.model, self.views = model, views
        self._worker: NewestWorker | None = None
        self._running: set[NewestWorker] = set()
        self._done: tuple[int, int, int, int, float] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_SETTLE_MS)
        self._timer.timeout.connect(self._start)
        for signal in (model.modelReset, model.layoutChanged, model.rowsRemoved):
            signal.connect(self.schedule)
        model.branch_refreshed.connect(self._branch_refreshed)

    @property
    def busy(self) -> bool:
        """Whether a pass is running."""
        return self._worker is not None

    def visible(self) -> bool:
        """Whether any view shows the column."""
        return any(not view.isColumnHidden(NEWEST) for view in self.views)

    def schedule(self, *_args: object) -> None:
        """Something may have changed: compute again shortly if the column is shown and the tree changed."""
        if self.visible():
            self._timer.start()

    def _branch_refreshed(self, _folder: Node) -> None:
        # A rescanned folder brings new nodes, keyed nowhere yet, even when the root's totals stay the same.
        self._done = None
        self.schedule()

    def stop(self, *, wait: bool = False) -> None:
        """Cancel the running pass; with ``wait``, until its thread has ended."""
        self._timer.stop()
        if self._worker is not None:
            self._worker.cancel.set()
            self._worker = None
        if wait:
            for worker in list(self._running):
                worker.cancel.set()
                wait_for(worker)

    def _start(self) -> None:
        root = self.model.root
        if root is None:
            self._done = None
            self.model.set_newest({})
            return
        if self.model.live or not self.visible():
            return
        fingerprint = _fingerprint(root)
        if fingerprint == self._done and self._worker is None:
            return
        self.stop()
        worker = NewestWorker(root, self)
        self._worker = worker
        self._running.add(worker)
        worker.ready.connect(lambda shown, newest: self._ready(worker, shown, newest))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()

    def _ready(self, worker: NewestWorker, root: Node, newest: dict[Node, float]) -> None:
        if worker is not self._worker or root is not self.model.root:
            return
        self._worker = None
        self._done = _fingerprint(root)
        self.model.set_newest(newest)
        for view in self.views:
            view.viewport().update()

    def _finished(self, worker: NewestWorker) -> None:
        self._running.discard(worker)
        if worker is self._worker:
            self._worker = None
        worker.deleteLater()
