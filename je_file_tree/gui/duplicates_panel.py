"""The Duplicates tab: files with the same content, grouped, with the space the extra copies take."""

from __future__ import annotations

import os

from dataclasses import replace

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QSize, Qt, Signal

from PySide6.QtGui import QIcon, QImage, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from je_file_tree.core.duplicates import (
    DEFAULT_MIN_SIZE, DuplicateGroup, DuplicateProgress, DuplicateResult, DuplicateSavings,
)
from je_file_tree.core.duplicates_compare import ComparisonScope, DriveTotal, METADATA_MODES, different_extensions
from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.similar_photos import MAX_DISTANCE, MAX_VARIANT_DISTANCE, SimilarPhotoResult
from je_file_tree.core.savings import Savings
from je_file_tree.gui.i18n import tr
from je_file_tree.gui import grouped_list
from je_file_tree.gui.copy_comparison import CopyComparison
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.group_cards import GroupActions
from je_file_tree.gui.live_compare import LiveCompareDialog
from je_file_tree.gui.scan_worker import DuplicatesWorker, wait_for
from je_file_tree.gui.duplicate_scope import ScopeDialog
from je_file_tree.gui.duplicate_savings_worker import DuplicateSavingsWorker
from je_file_tree.gui.tree_model import NODE_ROLE

MIN_SIZES = (1, 100 * 1024, DEFAULT_MIN_SIZE, 10 * 1024 * 1024, 100 * 1024 * 1024)
LISTED_GROUPS = 1000
_HEURISTICS = {"photos": 4, "bursts": 4, "media": 1, "frames": 4, "variants": 4, "audio": 4,
               "documents": 20, "structure": 10}
_DOCUMENTS = ("documents", "structure")  # their tolerance is a percentage of differing shingles
_MAX_DOCUMENT_DIFFERENCE = 50


def oldest_first(files: list[Node]) -> list[Node]:
    """Files by modification time, then path: the order of ``key=(modified, path)``.

    Paths are built only to break ties, each folder's path once. Native Windows: building all 99,000
    member paths for the tie-break took about 1 s of a 100,000-member rebuild (U-20261017-77).
    """
    folders: dict[int, str | None] = {}

    def path(file: Node) -> str:
        parent = file.parent
        if parent is None:
            return file.path or ""
        if id(parent) not in folders:
            folders[id(parent)] = parent.path
        base = folders[id(parent)]
        # os.path.join(*names) is a left fold, so this equals file.path.
        return os.path.join(base, file.name) if base is not None else (file.path or "")

    ordered = sorted(files, key=lambda file: file.modified)
    start = 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and ordered[end].modified == ordered[start].modified:
            end += 1
        if end - start > 1:
            ordered[start:end] = sorted(ordered[start:end], key=path)
        start = end
    return ordered


class DuplicatesPanel(QWidget):
    """Looks for duplicates on request (a ``DuplicatesWorker``) and lists the groups, oldest copy first.

    ``set_root(None)`` stops a search and disables the panel (while a scan runs); ``prune`` drops
    files that left the tree (moved to the Recycle Bin, or in a rescanned folder).
    """

    link_requested = Signal(object)
    queue_requested = Signal(object)  # verified duplicate copies the user sent to the review queue
    summary_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.unit = AUTO_UNIT
        self.model = grouped_list.GroupedListModel(self)
        self._init_folder_matches()
        self.view = grouped_list.build_view(self.model)
        self.min_size = QComboBox()
        self.kind = QComboBox()
        self.distance = QSpinBox()
        self.distance.setRange(0, MAX_DISTANCE)
        self.distance.setValue(4)
        self._distance_label = QLabel()
        self.start_button = QPushButton()
        self.stop_button = QPushButton()
        self.select_extra = QPushButton()
        self.keep_selected = QPushButton()
        self.compare = QPushButton()
        self.link_extra = QPushButton()
        self.scope_button = QPushButton()
        self.scope = ComparisonScope()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.estimate = QLabel()
        self.estimate.setWordWrap(True)
        self.estimate.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.estimate.setToolTip(tr("duplicates_estimate_assumption"))
        self._size_label = QLabel()
        self._busy = QProgressBar()
        self._busy.setRange(0, 0)
        self._busy.setMaximumWidth(120)
        self._root: Node | None = None
        self._worker: DuplicatesWorker | None = None
        self._search_workers: set[DuplicatesWorker] = set()
        self._estimator: DuplicateSavingsWorker | None = None
        self._comparison: CopyComparison | None = None
        self._estimate_workers: set[DuplicateSavingsWorker] = set()
        self._savings: DuplicateSavings | None = None
        self._groups: list[DuplicateGroup] = []
        self._drives: tuple[DriveTotal, ...] = ()
        self._found: DuplicateResult | None = None
        self._photos: SimilarPhotoResult | None = None
        self._progress: DuplicateProgress | tuple[int, int] | None = None
        self._stopped = False
        self._assemble()
        self.view.selectionModel().currentChanged.connect(lambda _current, _previous: self._keeper_button())
        self.retranslate()
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.set_root(None)

    # --- public API -------------------------------------------------------

    @property
    def groups(self) -> list[DuplicateGroup]:
        """The groups found, as they stand after files left the tree."""
        return self._groups

    @property
    def verified_groups(self) -> list[DuplicateGroup] | None:
        """Only completed exact-file searches supply evidence, including empty results."""
        if self._worker is not None or self._found is None or self.kind.currentData() not in ("exact", "other_suffix"):
            return None
        return self._groups

    @property
    def running(self) -> bool:
        """Whether a search is running."""
        return self._worker is not None or self._estimator is not None

    @property
    def _heuristic(self) -> str:
        """The selected nonexact search, or empty for verified file and folder matches."""
        kind = self.kind.currentData()
        return kind if kind in _HEURISTICS or kind in METADATA_MODES or kind == "archives" else ""

    @property
    def _words(self) -> str:
        return self._heuristic if self._heuristic in ("photos", "media") else "dupe"

    @property
    def _hint(self) -> str:
        if self._heuristic in METADATA_MODES:
            return tr("dupe_metadata_hint")
        if self._heuristic in ("frames", "variants", "audio", "archives", "bursts", *_DOCUMENTS):
            return tr(f"dupe_{self._heuristic}_hint")
        return tr(f"{self._words}_hint")

    @property
    def _folders_only(self) -> bool:
        return self.kind.currentData() in ("folders", "layout", "near_folders")

    def _choose_scope(self) -> None:
        if self.running or self._root is None:
            return
        dialog = ScopeDialog(self._root, self.scope, self)
        if dialog.exec() and dialog.root is self._root and dialog.scope != self.scope:
            self.scope = dialog.scope
            self.set_root(self._root)
        dialog.deleteLater()

    def _tolerance(self) -> None:
        key = ("media_distance" if self._heuristic == "media" else
               "dupe_documents_distance" if self._heuristic in _DOCUMENTS else "photos_distance")
        self._distance_label.setText(tr("dupe_variant_dist" if self._heuristic == "variants" else key))
        if self._heuristic:
            self.distance.setToolTip(self._hint)

    def _kind_changed(self) -> None:
        if self._heuristic in _HEURISTICS:
            self.distance.setMaximum(MAX_VARIANT_DISTANCE if self._heuristic == "variants" else
                                     _MAX_DOCUMENT_DIFFERENCE if self._heuristic in _DOCUMENTS else MAX_DISTANCE)
            self.distance.setValue(_HEURISTICS[self._heuristic])
        self._tolerance()
        self.set_root(self._root)

    def set_root(self, root: Node | None) -> None:
        """Look for duplicates beneath ``root`` from now on (None: nothing to search, the panel is idle)."""
        self.stop()
        if root is not self._root:
            self.scope = ComparisonScope()
        self._root = root
        self._drives = ()
        self._groups = []
        self._found = None
        self._photos = None
        self._savings = None
        self._stopped = False
        self._rebuild()
        self._update()

    def start(self) -> None:
        """Start looking for duplicates of the size chosen or larger."""
        if self._root is None or self.running:
            return
        try:
            self.scope.search_root(self._root)
        except ValueError:
            self.status.setText(tr("dupe_invalid"))
            return
        minimum = 1 if self._folders_only else int(self.min_size.currentData())
        kind = self.kind.currentData()
        mode = kind if kind in ("other_suffix", "layout", "near_folders") else self._heuristic
        worker = DuplicatesWorker(self._root, minimum, self, heuristic=mode,
                                  distance=self.distance.value(), scope=self.scope)
        worker.progressed.connect(lambda progress: worker is self._worker and self._show_progress(progress))
        worker.succeeded.connect(lambda result: worker is self._worker and self._show_result(result))
        worker.cancelled.connect(lambda: worker is self._worker and self._finish(stopped=True))
        worker.failed.connect(lambda reason: worker is self._worker and self._search_failed(reason))
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(lambda: self._search_workers.discard(worker))
        self._worker = worker
        self._search_workers.add(worker)
        self._progress = None
        self._stopped = False
        self._update()
        worker.start()

    def stop(self, *, wait: bool = False) -> None:
        """Stop a running search (``wait``: until its thread has ended); what was found so far is dropped."""
        if self._folder_dialog is not None:
            self._folder_dialog.reject()
            if wait:
                self._folder_dialog.shutdown()
        if self._comparison is not None:
            self._comparison.cancel(wait=wait)
        worker = self._worker
        self._cancel_estimate()
        if worker is not None:
            worker.stop()
        if wait:
            for pending in self._search_workers.copy() | self._estimate_workers.copy():
                wait_for(pending)
        self._worker = None
        if worker is not None:  # the results of a finished search stay
            self._stopped = True
        self._update()

    def prune(self) -> None:
        """Drop files that are no longer in the tree, and groups left with a single file."""
        root = self._root
        if self.running or self._folder_dialog is not None:
            self.stop()
        if self._photos is not None:
            self._photos = None
            self._rebuild()
            self._update()
        self._drives = ()
        if self._found is not None:
            self._found = replace(self._found, folders=[])
        self.folder_matches.clear()
        self.folder_matches.setVisible(False)
        if root is None or not self._groups:
            if self._folders_only:
                self._found = None
                self._update()
            return
        kept = []
        for group in self._groups:
            files = [node for node in group.files if node.is_in(root)]
            if self.kind.currentData() == "other_suffix" and not different_extensions(files):
                continue
            if len(files) > 1 and self.scope.accepts(files):
                kept.append(replace(group, files=files, kept=group.kept if group.kept in files else None,
                                    proofs={node: group.proofs[node] for node in files if node in group.proofs}))
        self._groups = kept
        self._savings = None
        self._rebuild()
        self._start_estimate()
        self._update()

    def select_extra_copies(self) -> None:
        """Select extras only in explicitly chosen groups that passed every metadata/protection check."""
        savings = self._savings
        if self.running or savings is None:
            return
        keepers = {row: group.kept for row, group in enumerate(self._groups[:LISTED_GROUPS])
                   if row < len(savings.issues) and savings.issues[row] is None}
        # 10k rows: individual selects took 156 s; two ranges and one update took 9–20 ms.
        selection = self.model.extra_selection(keepers)
        self.view.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.view.setFocus()

    def choose_kept_copy(self) -> None:
        """Make the current file the explicit keeper and recompute estimates/checks on a worker."""
        index = self.view.currentIndex()
        node = index.data(NODE_ROLE)
        row = index.parent().row()
        if self.running or self._heuristic or node is None or not 0 <= row < len(self._groups):
            return
        self._groups[row] = replace(self._groups[row], kept=node)
        self._savings = None
        # Native 100k-member choice: 811 ms rebuilding versus 15 ms in place (U-20261017-22).
        self.model.set_group_keeper(row, node, self.view.selectionModel())
        self._refresh_group_labels()
        self._start_estimate()

    def compare_copies(self) -> None:
        """Use the same keeper validation as the list, with no implicit choice from the preview."""
        if self._comparison is not None or not self.compare.isEnabled():
            return
        index = self.view.currentIndex()
        while index.isValid():
            dialog = CopyComparison(index, self.unit, self, exact=not self._heuristic,
                                    quality=self._photos.quality if self._photos is not None else None)
            self._comparison = dialog
            try:
                if dialog.exec() and dialog.choice.isValid() and not self._heuristic and not self.running:
                    self.view.selectionModel().setCurrentIndex(QModelIndex(dialog.choice),
                                                               QItemSelectionModel.NoUpdate)
                    self.choose_kept_copy()
                step, queued = dialog.step, list(dialog.queued)
            finally:
                self._comparison = None
                dialog.shutdown()
                dialog.deleteLater()
            if queued and not self._heuristic and not self.running:
                self.queue_requested.emit(queued)
            index = self._adjacent_member(index, step) if step and not self.running else QModelIndex()

    def _adjacent_member(self, index: QModelIndex, step: int) -> QModelIndex:
        """The first member of the group ``step`` groups away, made current; invalid past either end."""
        group = index.parent() if index.parent().isValid() else index
        target = self.model.index(group.row() + step, 0)
        member = self.model.index(0, 0, target) if target.isValid() else QModelIndex()
        if member.isValid():
            self.view.setCurrentIndex(member)
        return member

    def whole_similar_groups(self, nodes: list[Node]) -> list[list[Node]]:
        """Similar-file groups (photos, video, audio…) whose every member is in ``nodes``.

        Similar files carry no verified keeper, so nothing else stops a selection from taking the last one
        of a group; the move refuses such a group instead (#175: every group keeps at least one copy).
        """
        if self._photos is None:
            return []
        chosen = set(nodes)
        return [list(group.files) for group in self._photos.groups
                if len(group.files) > 1 and all(node in chosen for node in group.files)]

    def decisions_for(self, nodes: list[Node]) -> list[DuplicateGroup]:
        """All current duplicate groups touched by an approved file selection, including keeper mistakes."""
        chosen = set(nodes)
        return [group for group in self._groups if any(node in chosen for node in group.files)]

    def link_extra_copies(self) -> None:
        """Request bounded explicit-keeper exact groups; heuristic photos/folders cannot grant authority."""
        if groups := self.link_groups:
            self.link_requested.emit(groups)

    @property
    def link_groups(self) -> tuple[DuplicateGroup, ...]:
        """Idle exact-file decisions with explicit keepers; empty for heuristic or unfinished searches."""
        if self.running or self.verified_groups is None:
            return ()
        return tuple(group for group in self._groups if group.kept is not None)

    def set_unit(self, unit: str) -> None:
        """Show sizes in ``unit``."""
        format_size(0, unit)
        self.unit = unit
        self.model.set_unit(unit)
        self._refresh_group_labels()
        self._folder_lines()
        self._update()

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self._size_label.setText(tr("duplicates_min_size"))
        self.min_size.setAccessibleName(self._size_label.text())
        self.min_size.setToolTip(self._size_label.text())
        self.kind.setAccessibleName(tr("duplicates_kind"))
        self._distance_label.setBuddy(self.distance)
        current_kind = self.kind.currentData()
        self.kind.blockSignals(True)
        self.kind.clear()
        self.kind.addItem(tr("photos_exact"), "exact")
        self.kind.addItem(tr("photos_similar"), "photos")
        self.kind.addItem(tr("media_similar"), "media")
        for mode in ("bursts", "frames", "archives", *METADATA_MODES, "folders", "variants", "audio",
                     *_DOCUMENTS, "other_suffix", "layout", "near_folders"):
            self.kind.addItem(tr("dupe_" + mode), mode)
        self.kind.setCurrentIndex(max(0, self.kind.findData(current_kind)))
        self.kind.blockSignals(False)
        self._tolerance()
        self.estimate.setToolTip(tr("duplicates_estimate_assumption"))
        current = self.min_size.currentData()
        self.min_size.blockSignals(True)
        self.min_size.clear()
        for size in MIN_SIZES:
            self.min_size.addItem(tr("duplicates_any_size") if size <= 1 else format_size(size), size)
        position = self.min_size.findData(current if current is not None else DEFAULT_MIN_SIZE)
        self.min_size.setCurrentIndex(max(0, position))
        self.min_size.blockSignals(False)
        self.start_button.setText(tr("duplicates_find"))
        self.stop_button.setText(tr("duplicates_stop"))
        self.select_extra.setText(tr("duplicates_select_extra"))
        self.select_extra.setToolTip(tr("duplicates_select_extra_tip"))
        self.keep_selected.setText(tr("duplicates_keep_selected"))
        self.compare.setText(tr("group_compare"))
        self.link_extra.setText(tr("link_title"))
        self.link_extra.setToolTip(tr("link_hint"))
        self.actions.retranslate()
        self.model.retranslate()
        self._refresh_group_labels()
        self._folder_lines()
        self._update()

    # --- building ---------------------------------------------------------

    def _assemble(self) -> None:
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(lambda: self.stop())  # noqa: PLW0108 - clicked(bool) must not reach stop()
        self.select_extra.clicked.connect(self.select_extra_copies)
        self.keep_selected.clicked.connect(self.choose_kept_copy)
        self.view.keeper_requested.connect(self.choose_kept_copy)
        self.compare.clicked.connect(self.compare_copies)
        self.link_extra.clicked.connect(self.link_extra_copies)
        self.scope_button.clicked.connect(self._choose_scope)
        self._bar = bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        options = QHBoxLayout()
        controls = QHBoxLayout()
        for combo in (self.kind, self.min_size):
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        options.addWidget(self.kind, 2)
        options.addWidget(self._size_label)
        options.addWidget(self.min_size, 1)
        for widget in (self.start_button, self.stop_button, self._busy):
            controls.addWidget(widget)
        bar.addLayout(options, 1)
        bar.addLayout(controls)
        self.actions = GroupActions(self.view, "duplicates", (self.compare, self.keep_selected,
                                                              self.select_extra, self.link_extra,
                                                              self.scope_button))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addLayout(bar)
        threshold = QHBoxLayout()
        threshold.addWidget(self._distance_label)
        threshold.addWidget(self.distance)
        threshold.addStretch(1)
        layout.addLayout(threshold)
        layout.addWidget(self.actions)
        layout.addWidget(self.folder_actions)
        layout.addWidget(self.status)
        layout.addWidget(self.estimate)
        layout.addWidget(self.folder_matches)
        layout.addWidget(self.view, 1)

    def _fit_controls(self) -> None:
        fields = (self.kind, self._size_label, self.min_size, self.start_button, self.stop_button)
        if self._folders_only:
            fields = (self.kind, self.start_button, self.stop_button)
        needed = sum(field.sizeHint().width() for field in fields) + 6 * self._bar.spacing()
        if self.running:
            needed += self._busy.maximumWidth()
        compact = self.width() < needed
        direction = QHBoxLayout.Direction
        self._bar.setDirection(direction.TopToBottom if compact else direction.LeftToRight)
        label_width = sum(field.sizeHint().width() for field in fields[:3]) + 16
        self._size_label.setVisible(not self._folders_only and self.width() >= label_width)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_controls()

    def _rebuild(self) -> None:
        """Fill the list from ``_groups`` (the most extra space first, up to ``LISTED_GROUPS``), oldest copy first."""
        if self._heuristic:
            self._rebuild_photos()
            return
        self.view.setUniformRowHeights(True)
        groups = [(self._group_title(position, group),
                   oldest_first(group.files))
                  for position, group in enumerate(self._groups[:LISTED_GROUPS])]
        grouped_list.fill(self.model, self.view, groups, self.unit, tips=[title for title, _files in groups],
                          keepers=[group.kept for group in self._groups[:LISTED_GROUPS]])
        self._folder_lines()

    def _rebuild_photos(self) -> None:
        photos = self._photos
        groups = self._photo_groups()
        icons = {}
        if photos is not None:
            for _title, files in groups:
                for node in files:
                    if data := photos.thumbnails.get(node):
                        icons[node] = QIcon(QPixmap.fromImage(QImage.fromData(data)))
        grouped_list.fill(self.model, self.view, groups, self.unit, tips=[self._hint] * len(groups),
                          icons=icons)
        self.view.setUniformRowHeights(False)
        self.view.setIconSize(QSize(64, 64))
        self.folder_matches.clear()
        self.folder_matches.hide()

    def _photo_groups(self) -> list[tuple[str, list[Node]]]:
        photos = self._photos
        groups, remaining = [], LISTED_GROUPS
        if photos is not None:
            for group in photos.groups[:LISTED_GROUPS]:
                files = self.scope.sample(group.files, remaining)
                if not files:
                    break
                title = tr(f"{self._words}_group", count=format_count(len(group.files)), distance=photos.distance)
                groups.append((title, files))
                remaining -= len(files)
        return groups

    def _init_folder_matches(self) -> None:
        self._folder_dialog = None
        self.folder_matches = QListWidget()
        self.folder_matches.itemActivated.connect(self._compare_folders)
        self.folder_matches.currentItemChanged.connect(self._folder_buttons)
        self.folder_compare = QPushButton()
        self.folder_compare.clicked.connect(lambda: self._compare_folders(self.folder_matches.currentItem()))
        self.folder_scope = QPushButton()
        self.folder_scope.clicked.connect(self._choose_scope)
        self.folder_actions = DialogRow(self.folder_compare, self.folder_scope)
        self.folder_matches.setMaximumHeight(110)
        self.folder_matches.setVisible(False)

    def _folder_lines(self) -> None:
        self.folder_matches.clear()
        layout = self.kind.currentData() == "layout"
        for row in self._drives[:LISTED_GROUPS]:
            self.folder_matches.addItem(tr("dupe_drive_stats", label=row.label, groups=format_count(row.groups),
                                           files=format_count(row.files), size=format_size(row.size, self.unit)))
        matches = self._found.folders[:LISTED_GROUPS] if self._found is not None else []
        for group in matches:
            if self._root is None or any(not folder.is_in(self._root) for folder in group.folders):
                continue
            original = group.folders[0]
            for copy in group.folders[1:]:
                if self.folder_matches.count() == LISTED_GROUPS:
                    break
                text = tr("dupe_layout_row" if layout else "duplicate_folder_match",
                          copy=copy.path, original=original.path,
                          size=format_size(group.size, self.unit), files=format_count(group.files))
                if group.overlap:
                    shared, total = group.overlap
                    text = tr("dupe_near_row", left=original.path, right=copy.path,
                              shared=format_count(shared), total=format_count(total), percent=100 * shared // total)
                self.folder_matches.addItem(text)
                item = self.folder_matches.item(self.folder_matches.count() - 1)
                item.setData(Qt.UserRole, (original, copy))
                item.setToolTip(text + "\n" + tr("dupe_open_pair"))
        self.folder_matches.setMaximumHeight(16777215 if self._folders_only else 110)
        self.folder_matches.setVisible(self.folder_matches.count() > 0)
        self.folder_matches.setToolTip(self._folder_hint())

    def _folder_hint(self) -> str:
        key = {"layout": "dupe_layout_hint", "near_folders": "dupe_near_hint"}.get(
            self.kind.currentData(), "duplicate_folder_tip")
        return tr(key) + " " + tr("dupe_open_pair")

    def _folder_buttons(self) -> None:
        self.folder_actions.setVisible(self._folders_only)
        self.actions.setVisible(not self._folders_only)
        self.folder_scope.setEnabled(self.scope_button.isEnabled())
        self.folder_scope.setText(self.scope_button.text())
        self.folder_compare.setText(tr("dupe_differences"))
        item = self.folder_matches.currentItem()
        self.folder_compare.setEnabled(not self.running and bool(item and item.data(Qt.UserRole)))

    def _compare_folders(self, item) -> None:
        pair = item.data(Qt.UserRole) if item else None
        if not pair or self.running or self._folder_dialog is not None or self._root is None:
            return
        if not all(folder.is_in(self._root) and folder.path for folder in pair):
            return
        dialog = LiveCompareDialog((pair[0].path, pair[1].path), self.unit, self, recorded=pair)
        self._folder_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._folder_dialog = None
            dialog.shutdown()
            dialog.deleteLater()

    # --- a search ---------------------------------------------------------

    def _show_progress(self, progress: DuplicateProgress | tuple[int, int]) -> None:
        self._progress = progress
        self._update()

    def _show_result(self, result: DuplicateResult | SimilarPhotoResult) -> None:
        self._drives = self._worker.drive_totals if self._worker is not None and not self._folders_only else ()
        self._photos = result if isinstance(result, SimilarPhotoResult) else None
        if self._folders_only and isinstance(result, DuplicateResult):
            result = replace(result, groups=[])
        self._found = result if isinstance(result, DuplicateResult) else None
        self._groups = list(result.groups) if isinstance(result, DuplicateResult) else []
        self._savings = None
        self._rebuild()
        self._finish(stopped=False)
        self._start_estimate()

    def _finish(self, *, stopped: bool) -> None:
        self._worker = None
        self._stopped = stopped
        self._update()

    def _search_failed(self, reason: str) -> None:
        self._finish(stopped=False)
        self.status.setText(tr("duplicates_failed", reason=reason))

    def _update(self) -> None:
        running = self._worker is not None
        self.scope_button.setEnabled(self._root is not None and not self.running)
        scope = "scope" if self.scope.location == "all" else self.scope.location
        self.scope_button.setText(tr("dupe_" + scope))
        self.min_size.setEnabled(self._root is not None and not self.running)
        self.min_size.setVisible(not self._folders_only)
        self._size_label.setVisible(not self._folders_only)
        self.view.setVisible(not self._folders_only)
        self._folder_buttons()
        self.actions.fit()
        self.kind.setEnabled(not self.running)
        photos = bool(self._heuristic)
        self.view.keeper_controls = not photos and not self.running
        self.view.viewport().update()
        self.distance.setEnabled(not self.running)
        self.distance.setVisible(self._heuristic in _HEURISTICS)
        self._distance_label.setVisible(self._heuristic in _HEURISTICS)
        find = "dupe_metadata_find" if self._words == "dupe" else f"{self._words}_find"
        action = "dupe_find_pairs" if self._folders_only else find if photos else "duplicates_find"
        self.start_button.setText(tr(action))
        self.start_button.setEnabled(self._root is not None and not self.running)
        self.stop_button.setEnabled(self.running)
        self._busy.setVisible(self.running)
        self._fit_controls()
        eligible = self._savings is not None and any(issue is None for issue in self._savings.issues)
        self.select_extra.setEnabled(bool(self._groups) and eligible and not self.running)
        self.link_extra.setEnabled(not self.running and not photos and self._found is not None
                                   and self._root is not None and self._root.path is not None
                                   and any(group.kept is not None for group in self._groups))
        self._keeper_button()
        self.status.setText(self._status_text())
        self.estimate.setVisible(bool(self._groups) and not running and not photos)
        self.estimate.setText(self._estimate_text())
        self.summary_changed.emit()

    @property
    def extra_bytes(self) -> int | None:
        """Only report proven duplicate bytes, never heuristic matches or folder sums."""
        if self.verified_groups is None:
            return None
        return sum(group.extra for group in self._groups)

    def _keeper_button(self) -> None:
        index = self.view.currentIndex()
        entry = not self.running and index.data(NODE_ROLE) is not None
        self.keep_selected.setEnabled(entry and not self._heuristic)
        self.compare.setEnabled(entry and self.model.rowCount(index.parent()) > 1)

    def _cancel_estimate(self) -> None:
        if self._estimator is not None:
            self._estimator.stop()
            self._estimator = None

    def _start_estimate(self) -> None:
        self._cancel_estimate()
        if self._root is None or not self._groups:
            self._update()
            return
        worker = DuplicateSavingsWorker(self._groups, self._root, LISTED_GROUPS, self)
        worker.done.connect(lambda savings: worker is self._estimator and self._show_savings(savings))
        worker.finished.connect(lambda: self._estimate_workers.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._estimator = worker
        self._estimate_workers.add(worker)
        self._update()
        worker.start()

    def _show_savings(self, savings: DuplicateSavings) -> None:
        self._estimator = None
        self._savings = savings
        self._refresh_group_labels()
        self._update()

    def _refresh_group_labels(self) -> None:
        if self._heuristic:
            labels = [(title, self._hint) for title, _files in self._photo_groups()]
        else:
            titles = [self._group_title(row, group) for row, group in enumerate(self._groups[:LISTED_GROUPS])]
            labels = [(title, title) for title in titles]
        self.model.set_group_labels(labels)

    def _savings_text(self, value: Savings) -> str:
        maximum = value.recoverable_max
        recovery = tr("size_unknown") if maximum is None else (
            f"{format_size(value.recoverable_min, self.unit)} – {format_size(maximum, self.unit)}")
        allocated = tr("size_unknown") if maximum is None else format_size(value.allocated, self.unit)
        return tr("duplicates_savings", allocated=allocated, recoverable=recovery)

    def _estimate_text(self) -> str:
        if self._savings is not None:
            return self._savings_text(self._savings.total) + " " + tr("duplicates_estimate_assumption")
        return tr("duplicates_estimating") if self._estimator is not None else tr("duplicates_estimate_unavailable")

    def _group_title(self, position: int, group: DuplicateGroup) -> str:
        title = tr("duplicates_group", count=format_count(len(group.files)), size=format_size(group.size, self.unit),
                   extra=format_size(group.extra, self.unit))
        if self._savings is not None and position < len(self._savings.groups):
            title += " " + self._savings_text(self._savings.groups[position])
        title += " " + (tr("duplicates_kept_path", path=group.kept.path) if group.kept is not None
                         else tr("duplicates_choose_keeper"))
        if self._savings is not None and position < len(self._savings.issues):
            issue = self._savings.issues[position]
            if issue is not None and issue != "duplicate_choose":
                title += " " + tr("duplicates_group_blocked", reason=tr(f"trash_skip_{issue}"))
        return title

    def _status_text(self) -> str:
        return self._photo_status() if self._heuristic else self._exact_status()

    def _folder_status(self) -> str:
        text = tr("dupe_folders_summary", groups=format_count(len(self._found.folders)),
                  skipped=format_count(self._found.skipped))
        if self.kind.currentData() == "layout":
            text = tr("dupe_layout_summary", groups=format_count(len(self._found.folders)))
            text += " " + self._folder_hint()
        elif self.kind.currentData() == "near_folders":
            text = tr("dupe_near_summary", count=format_count(len(self._found.folders))) + " " + self._folder_hint()
            if self._found.folders_limited:
                text += " " + tr("dupe_near_limit")
        else:
            text += " " + tr("dupe_open_pair")
        if sum(len(group.folders) - 1 for group in self._found.folders) > LISTED_GROUPS:
            text += " " + tr("dupe_limit", count=format_count(LISTED_GROUPS))
        return text

    def _exact_status(self) -> str:
        if self._worker is not None:
            progress = self._progress
            if progress is None:
                return tr("duplicates_starting")
            return tr("duplicates_running", files=format_count(progress.files_read),
                      total=format_count(progress.files_total), read=format_size(progress.bytes_read, self.unit),
                      bytes=format_size(progress.bytes_total, self.unit))
        if self._stopped:
            return tr("duplicates_stopped")
        if self._found is None:
            return self._folder_hint() if self._folders_only else tr("duplicates_hint")
        if not self._groups:
            return self._folder_status() if self._folders_only else tr("duplicates_none")
        extra = sum(group.extra for group in self._groups)
        text = tr("duplicates_summary", groups=format_count(len(self._groups)), extra=format_size(extra, self.unit))
        if len(self._groups) > LISTED_GROUPS:
            text += " " + tr("duplicates_limited", shown=format_count(LISTED_GROUPS))
        if self._found.skipped:
            text += " " + tr("duplicates_skipped", count=format_count(self._found.skipped))
        return text

    def _photo_status(self) -> str:
        if self._worker is not None:
            read, skipped = self._progress if isinstance(self._progress, tuple) else (0, 0)
            return tr(f"{self._words}_running", read=format_count(read), skipped=format_count(skipped))
        if self._stopped:
            return tr("duplicates_stopped")
        if self._photos is None:
            return self._hint
        result = self._photos
        text = tr(f"{self._words}_summary", groups=format_count(len(result.groups)),
                  read=format_count(result.files_read), skipped=format_count(result.skipped))
        text += " " + self._hint
        if result.limited or sum(len(group.files) for group in result.groups) > LISTED_GROUPS:
            text += " " + tr("dupe_limit", count=format_count(LISTED_GROUPS))
        return text
