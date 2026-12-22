"""Compare up to three members side by side, without reading files unless preview is requested."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSignalBlocker, Qt
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QLineEdit,
    QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QVBoxLayout, QWidget,
)

from je_file_tree.core.duplicates_compare import recommend, recommend_chain
from je_file_tree.core.node import Node
from je_file_tree.core.formatting import format_time
from je_file_tree.core.similar_photos import MediaQuality
from je_file_tree.gui.dialog_cards import DialogRow, stack_widgets
from je_file_tree.gui.image_overlay import OverlayPanel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.preview_pane import PreviewPane
from je_file_tree.gui.tree_model import NODE_ROLE
from je_file_tree.gui.worker_lifecycle import WorkerDialog


_THREE_COLUMNS = 3


def _scaled(pixmap: QPixmap, percent: int) -> QPixmap:
    return pixmap.scaledToWidth(max(1, pixmap.width() * percent // 100), Qt.SmoothTransformation)


def _link_scroll(bars) -> None:
    """Share relative travel across different image sizes and retain it as previews arrive."""
    fraction = 0.0

    def align() -> None:
        for bar in bars:
            bar.setValue(round(fraction * bar.maximum()))

    def moved(source) -> None:
        nonlocal fraction
        if source.maximum():
            fraction = source.sliderPosition() / source.maximum()
            align()

    for bar in bars:
        bar.actionTriggered.connect(lambda _action, source=bar: moved(source))
        bar.rangeChanged.connect(align)


class _ZoomPreview(PreviewPane):
    def __init__(self, thumbnail: QLabel):
        super().__init__(picture=QLabel())  # scaled by the zoom and scrolled, never fitted to the width
        self.thumbnail = thumbnail
        self.viewport = QScrollArea()
        self.viewport.setAlignment(Qt.AlignCenter)
        self.viewport.setMinimumHeight(140)
        self.viewport.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.viewport.setWidget(self.picture)
        self.layout().addWidget(self.viewport, 1)
        self.viewport.hide()
        self.percent = 100
        self.original = QPixmap()

    def set_node(self, node: Node | None, *, active: bool) -> None:
        self.original = QPixmap()
        self.viewport.hide()
        self.thumbnail.setVisible(not self.thumbnail.pixmap().isNull())
        super().set_node(node, active=active)

    def _ready(self, worker, preview, image):
        if worker is not self._current:
            return
        super()._ready(worker, preview, image)
        if image is not None:
            self.original = QPixmap.fromImage(image)
            self.scale_picture(self.percent)
            self.thumbnail.hide()
            self.viewport.show()

    def scale_picture(self, percent: int) -> None:
        self.percent = percent
        if not self.original.isNull() and not self.picture.pixmap().isNull():
            self.picture.setPixmap(_scaled(self.original, percent))
            self.picture.adjustSize()


class _Member(QWidget):
    def __init__(self, dialog: CopyComparison, label: str, position: int) -> None:
        super().__init__()
        self.dialog = dialog
        self.position = QSpinBox()
        self.position.setPrefix(tr(label) + "  ")
        self.position.setAccessibleName(tr(label))
        self.position.setRange(1, dialog.count)
        self.position.setKeyboardTracking(False)
        self.position.setSuffix(f" / {dialog.count}")
        self.position.setValue(position + 1)
        self.description = QPlainTextEdit()
        self.description.setReadOnly(True)
        self.description.setTabChangesFocus(True)
        self.description.setAccessibleName(tr(label))
        self.description.setMinimumHeight(125)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.picture = QPixmap()
        self.frame = QLabel()
        self.frame.setWordWrap(True)
        self.frame.setAlignment(Qt.AlignCenter)
        self.frame_view = QScrollArea()
        self.frame_view.setMinimumHeight(145)
        self.frame_view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.frame_view.setWidgetResizable(True)
        self.frame_view.setWidget(self.frame)
        self.frame_view.hide()
        self.frame.hide()
        self.preview = _ZoomPreview(self.image)
        self.preview.unit = dialog.unit
        self.keep = QPushButton(tr("duplicates_keep_selected"))
        self.keep.setAutoDefault(False)
        self.keep.setVisible(dialog.exact)
        self.keep.clicked.connect(lambda: dialog.choose(self.index()))
        layout = QVBoxLayout(self)
        stack_widgets(layout, (self.position, self.description, self.keep, self.image, self.frame_view, self.preview))
        layout.setStretchFactor(self.preview, 1)
        layout.setStretchFactor(self.frame_view, 1)
        self.previous = self.position.value()
        self.position.valueChanged.connect(lambda value: dialog.switch(self, value))
        self.update_copy()

    def index(self) -> QModelIndex:
        group = self.dialog.group
        if not group.isValid():
            return QModelIndex()
        return group.model().index(self.position.value() - 1, 0, group)

    def display(self, value: int) -> None:
        with QSignalBlocker(self.position):
            self.position.setValue(value)
        self.previous = value
        self.update_copy()

    def update_copy(self) -> None:
        index = self.index()
        node = index.data(NODE_ROLE)
        if node is None:
            return
        values = [index.data(), node.path, f"{tr('column_size')}  {index.siblingAtColumn(1).data()}",
                  f"{tr('column_modified')}  {index.siblingAtColumn(3).data()}"]
        if self.dialog.exact and index.row() == 0 and node.modified > 0:
            values.append(tr("group_suggestion"))
        if node.created:
            values.append(f"{tr('column_created')}  {format_time(node.created)}")
        facts = self.dialog.quality.get(node)
        if facts:
            pixels = f"{facts.width}×{facts.height}" if facts.width and facts.height else tr("size_unknown")
            values.append(tr("dupe_quality", pixels=pixels, tags=facts.tags))
            if facts.capture:
                shot = facts.capture
                taken = str(shot.taken)
                if shot.taken.microsecond:
                    taken = taken.rstrip("0")
                values.insert(1, tr("dupe_capture", camera=shot.camera, taken=f"{taken} {shot.offset}".strip()))
            if facts.image_format:
                values.append(tr("dupe_decoded", fmt=facts.image_format))
            if facts.video_seconds is not None:
                duration = f"{facts.video_seconds:.3f} s" if facts.video_seconds else tr("size_unknown")
                values.append(tr("dupe_length", duration=duration))
            if facts.detail:
                values.append(tr("dupe_detail_score", score=f"{facts.detail / 10:.1f}"))
        self.description.setPlainText("\n".join(values))
        self.preview.set_node(node, active=True)
        self.zoom(self.dialog.zoom.value())

    def set_video(self, active: bool) -> None:
        self.picture = QPixmap()
        self.frame.clear()
        self.frame.setMinimumSize(0, 0)
        self.frame_view.setVisible(active)
        self.frame.setVisible(active)
        self.preview.setVisible(not active)
        if active:
            self.preview.enabled.setChecked(False)
            self.image.hide()
        else:
            self.zoom(self.dialog.zoom.value())

    def zoom(self, percent: int) -> None:
        if not self.frame.isHidden():
            if not self.picture.isNull():
                pixmap = _scaled(self.picture, percent)
                self.frame.setMinimumSize(pixmap.size())
                self.frame.setPixmap(pixmap)
            return
        index = self.index()
        icon = index.data(Qt.DecorationRole)
        self.image.clear()
        if isinstance(icon, QIcon):
            image = icon.pixmap(112, 112)
            if not image.isNull():
                self.image.setPixmap(_scaled(image, percent))
        self.image.setVisible(not self.image.pixmap().isNull() and self.preview.viewport.isHidden())
        self.preview.scale_picture(percent)


class CopyComparison(WorkerDialog):
    """Only an explicit keeper button can return a decision, and only for an exact match."""

    def __init__(self, index: QModelIndex, unit: str, parent: QWidget, *, exact: bool,
                 quality: dict[Node, MediaQuality] | None = None) -> None:
        super().__init__(parent)
        self.unit, self.exact = unit, exact
        self.group = QPersistentModelIndex(index.parent())
        self.count = index.model().rowCount(index.parent())
        self.quality = {}
        if quality:
            for row in range(self.count):
                node = index.model().index(row, 0, self.group).data(NODE_ROLE)
                if node in quality:
                    self.quality[node] = quality[node]
        self.choice = QPersistentModelIndex()
        self.step = 0  # -1 or 1: the user asked for the previous or next group
        self.queued: list[Node] = []  # copies the user added to the review queue from here
        self.setWindowTitle(tr("group_compare"))
        fit_window(self, 1020 if self.count >= _THREE_COLUMNS else 820, 680)
        layout = QVBoxLayout(self)
        hint = QLabel(index.parent().data(Qt.ToolTipRole) or index.parent().data())
        hint.setTextFormat(Qt.PlainText)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self._build_suggestions(layout)
        self.pin = QCheckBox(tr("group_pin"))
        self.three = QCheckBox(tr("group_three"))
        self.three.setVisible(self.count >= _THREE_COLUMNS)
        self.overlay_check = QCheckBox(tr("overlay_title"))
        layout.addWidget(DialogRow(self.zoom, self.pin, self.three, self.overlay_check))
        self.timeline = None
        self._build_members(layout, index.row())
        if len(self.quality) == self.count and all(q.video_seconds is not None for q in self.quality.values()):
            from je_file_tree.gui.video_timeline import VideoTimeline  # noqa: PLC0415 - optional video decoder
            self.timeline = VideoTimeline(self)
            layout.insertWidget(layout.count() - 1, self.timeline)
        self.overlay = OverlayPanel(lambda: (self.left.preview.original, self.right.preview.original))
        self.overlay.hide()
        self.overlay_check.toggled.connect(self.overlay.setVisible)
        layout.insertWidget(layout.count() - (1 if self.timeline else 0), self.overlay)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(self._group_row(index))
        layout.addWidget(buttons)
        index.model().modelAboutToBeReset.connect(self.cancel)

    def _group_row(self, index: QModelIndex) -> QWidget:
        """Previous/next group (Ctrl+PgUp/PgDown), keep (Alt+K) and queue (Alt+Q) for the right copy."""
        groups = index.model().rowCount()
        row = index.parent().row()
        self.previous_group = QPushButton(tr("compare_previous_group"))
        self.next_group = QPushButton(tr("compare_next_group"))
        self.queue_right = QPushButton(tr("compare_queue_right"))
        self.previous_group.setEnabled(row > 0)
        self.next_group.setEnabled(0 <= row < groups - 1)
        self.queue_right.setVisible(self.exact)  # only verified exact copies may enter the review queue
        self.feedback = QLabel()
        self.feedback.setTextFormat(Qt.PlainText)
        for button, sequence, slot in ((self.previous_group, "Ctrl+PgUp", lambda: self._go(-1)),
                                       (self.next_group, "Ctrl+PgDown", lambda: self._go(1)),
                                       (self.queue_right, "Alt+Q", self._queue_right)):
            button.setAutoDefault(False)
            button.setToolTip(sequence)
            button.clicked.connect(slot)
            QShortcut(QKeySequence(sequence), self).activated.connect(slot)
        QShortcut(QKeySequence("Alt+K"), self).activated.connect(self._keep_right)
        return DialogRow(self.previous_group, self.next_group, self.queue_right, self.feedback, stretch=3)

    def _go(self, step: int) -> None:
        button = self.previous_group if step < 0 else self.next_group
        if button.isEnabled():
            self.step = step
            self.accept()

    def _keep_right(self) -> None:
        if self.exact and not self.right.keep.isHidden() and self.right.keep.isEnabled():
            self.right.keep.click()

    def _queue_right(self) -> None:
        node = self.right.index().data(NODE_ROLE)
        if not self.exact or node is None:
            return
        if node not in self.queued:
            self.queued.append(node)
        self.feedback.setText(tr("compare_queued", name=node.name, count=len(self.queued)))

    def _build_members(self, layout: QVBoxLayout, row: int) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        members = QHBoxLayout(content)
        self.left = _Member(self, "group_left", 0)
        self.middle = _Member(self, "group_middle", 0)
        self.right = _Member(self, "group_right", row or 1)
        self.members = (self.left, self.middle, self.right)
        for member in self.members:
            members.addWidget(member, 1)
        views = [member.preview.viewport for member in self.members]
        _link_scroll([view.horizontalScrollBar() for view in views])
        _link_scroll([view.verticalScrollBar() for view in views])
        _link_scroll([m.frame_view.horizontalScrollBar() for m in self.members])
        _link_scroll([m.frame_view.verticalScrollBar() for m in self.members])
        self._toggle_middle(False)
        self.pin.toggled.connect(self.left.position.setDisabled)
        self.three.toggled.connect(self._toggle_middle)
        self.zoom.valueChanged.connect(self._zoom)
        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _zoom(self, value: int) -> None:
        for member in self.members:
            if not member.isHidden():
                member.zoom(value)

    def _toggle_middle(self, visible: bool) -> None:
        visible = visible and self.count >= _THREE_COLUMNS and self.group.isValid()
        self.middle.setVisible(visible)
        self.middle.setEnabled(visible)
        if visible:
            left, right = self.left.position.value(), self.right.position.value()
            if (left, right) == (1, 2) and any(q.capture for q in self.quality.values()):
                self.right.display(_THREE_COLUMNS)
                self.middle.display(2)
            else:
                self.middle.display(next(i for i in range(1, _THREE_COLUMNS + 1) if i not in (left, right)))
        else:
            self.middle.preview.set_node(None, active=False)
            self.middle.preview.enabled.setChecked(False)
        if self.timeline:
            self.timeline.refresh()

    def switch(self, member: _Member, value: int) -> None:
        """Swap visible copies on collision, skipping a locked reference when stepping."""
        if not self.group.isValid() or not member.position.isEnabled():
            with QSignalBlocker(member.position):
                member.position.setValue(member.previous)
            return
        if self.pin.isChecked() and value == self.left.position.value():
            candidate = value + (1 if value > member.previous else -1)
            value = candidate if 1 <= candidate <= self.count else member.previous
        for other in self.members:
            if other is not member and not other.isHidden() and other.previous == value:
                other.display(member.previous)
                break
        member.display(value)
        if self.timeline:
            self.timeline.refresh()

    def _build_suggestions(self, layout: QVBoxLayout) -> None:
        self.strategy = QComboBox()
        self.strategy.setAccessibleName(tr("dupe_suggest"))
        for key in ("oldest", "newest", "drive", "folder", "resolution", "metadata", "created", "detail"):
            if key == "detail" and not any(q.detail for q in self.quality.values()):
                continue
            if key not in ("resolution", "metadata") or self.quality:
                self.strategy.addItem(tr("dupe_" + key), key)
        for fmt in sorted({q.image_format for q in self.quality.values() if q.image_format}):
            self.strategy.addItem(tr("dupe_format", fmt=fmt), "format:" + fmt)
        # Tie-breakers: each later rule decides only between copies the earlier rules left equal.
        self.then = [QComboBox(), QComboBox()]
        for combo in self.then:
            combo.setAccessibleName(tr("dupe_then"))
            combo.addItem(tr("dupe_then_none"), "")
            for index in range(self.strategy.count()):
                combo.addItem(tr("dupe_then_rule", rule=self.strategy.itemText(index)), self.strategy.itemData(index))
        self.suggest = QPushButton(tr("dupe_suggest"))
        self.suggest.setAutoDefault(False)
        self.suggest.clicked.connect(self._show_suggestion)
        self.zoom = QSpinBox()
        self.zoom.setRange(50, 400)
        self.zoom.setSingleStep(25)
        self.zoom.setValue(100)
        self.zoom.setPrefix(tr("dupe_zoom") + " ")
        self.zoom.setSuffix("%")
        layout.addWidget(DialogRow(self.strategy, *self.then, self.suggest, stretch=0))
        self.path = QLineEdit()
        self.pick = QPushButton(tr("choose_folder_title"))
        self.pick.clicked.connect(self._pick)
        self.location = DialogRow(self.path, self.pick, stretch=0)
        layout.addWidget(self.location)
        self.notice = QLabel(tr("dupe_none"))
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.strategy.currentIndexChanged.connect(self._strategy_changed)
        self._strategy_changed()

    def _strategy_changed(self) -> None:
        rules = {self.strategy.currentData(), *(combo.currentData() for combo in self.then)}
        self.location.setVisible(bool(rules & {"folder", "drive"}))
        self.path.setAccessibleName(self.strategy.currentText())
        self.notice.hide()

    def _pick(self) -> None:
        path = QFileDialog.getExistingDirectory(self, self.strategy.currentText(), self.path.text())
        if path:
            self.path.setText(path)

    def _show_suggestion(self) -> None:
        if not self.group.isValid():
            return
        model = self.group.model()
        files = [model.index(i, 0, self.group).data(NODE_ROLE) for i in range(self.count)]
        rules = [self.strategy.currentData(), *(combo.currentData() for combo in self.then if combo.currentData())]
        selected = (recommend(files, rules[0], self.path.text(), self.quality) if len(rules) == 1
                    else recommend_chain(files, rules, self.path.text(), self.quality))
        self.notice.setVisible(selected is None)
        if selected is not None:
            position = files.index(selected) + 1
            if position != self.left.position.value():
                target = self.right if self.pin.isChecked() else self.left
                target.position.setValue(position)

    def choose(self, index: QModelIndex) -> None:
        if self.exact and self.group.isValid() and index.parent() == self.group and index.data(NODE_ROLE) is not None:
            self.choice = QPersistentModelIndex(index)
            self.accept()

    def cancel(self, *, wait: bool = False) -> None:
        """Discard even a keeper choice currently waiting for a preview thread to join."""
        self.choice = QPersistentModelIndex()
        self.group = QPersistentModelIndex()
        self.reject()
        if wait:
            self.shutdown()

    def shutdown(self, *, wait: bool = True) -> None:
        if self.timeline:
            self.timeline.stop(wait=wait)
        for member in self.members:
            member.preview.set_node(None, active=False)
            member.preview.stop(wait=wait)

    def done(self, result: int) -> None:
        if not self.defer_done(result):
            super().done(result)
