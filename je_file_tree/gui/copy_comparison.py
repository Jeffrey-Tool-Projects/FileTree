"""Compare two captured members side by side, without reading either unless preview is requested."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QLineEdit,
    QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from je_file_tree.core.duplicates_compare import recommend
from je_file_tree.core.node import Node
from je_file_tree.core.formatting import format_time
from je_file_tree.core.similar_photos import MediaQuality
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.preview_pane import PreviewPane
from je_file_tree.gui.tree_model import NODE_ROLE
from je_file_tree.gui.worker_lifecycle import WorkerDialog


def _scaled(pixmap: QPixmap, percent: int) -> QPixmap:
    return pixmap.scaledToWidth(max(1, pixmap.width() * percent // 100), Qt.SmoothTransformation)


class _ZoomPreview(PreviewPane):
    def __init__(self):
        super().__init__()
        self.percent = 100
        self.original = QPixmap()

    def _ready(self, worker, preview, image):
        if worker is not self._current:
            return
        super()._ready(worker, preview, image)
        if image is not None:
            self.original = QPixmap.fromImage(image)
            self.scale_picture(self.percent)

    def scale_picture(self, percent: int) -> None:
        self.percent = percent
        if not self.original.isNull() and not self.picture.pixmap().isNull():
            self.picture.setPixmap(_scaled(self.original, percent))


class _Member(QWidget):
    def __init__(self, dialog: CopyComparison, label: str, position: int) -> None:
        super().__init__()
        self.dialog = dialog
        self.position = QSpinBox()
        self.position.setPrefix(tr(label) + "  ")
        self.position.setAccessibleName(tr(label))
        self.position.setRange(1, dialog.count)
        self.position.setSuffix(f" / {dialog.count}")
        self.position.setValue(position + 1)
        self.description = QPlainTextEdit()
        self.description.setReadOnly(True)
        self.description.setTabChangesFocus(True)
        self.description.setAccessibleName(tr(label))
        self.description.setMinimumHeight(150)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.preview = _ZoomPreview()
        self.preview.unit = dialog.unit
        self.keep = QPushButton(tr("duplicates_keep_selected"))
        self.keep.setAutoDefault(False)
        self.keep.setVisible(dialog.exact)
        self.keep.clicked.connect(lambda: dialog.choose(self.index()))
        layout = QVBoxLayout(self)
        for widget in (self.position, self.description, self.keep, self.image, self.preview):
            layout.addWidget(widget)
        self.position.valueChanged.connect(self.update_copy)
        self.update_copy()

    def index(self) -> QModelIndex:
        group = self.dialog.group
        if not group.isValid():
            return QModelIndex()
        return group.model().index(self.position.value() - 1, 0, group)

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
            if facts.detail:
                values.append(tr("dupe_detail_score", score=f"{facts.detail / 10:.1f}"))
        self.description.setPlainText("\n".join(values))
        self.zoom(self.dialog.zoom.value())
        self.preview.set_node(node, active=True)

    def zoom(self, percent: int) -> None:
        index = self.index()
        icon = index.data(Qt.DecorationRole)
        self.image.clear()
        if isinstance(icon, QIcon):
            image = icon.pixmap(112, 112)
            if not image.isNull():
                self.image.setPixmap(_scaled(image, percent))
        self.image.setVisible(isinstance(icon, QIcon))
        self.preview.scale_picture(percent)


class CopyComparison(WorkerDialog):
    """Only an explicit keeper button can return a decision, and only for an exact match."""

    def __init__(self, index: QModelIndex, unit: str, parent: QWidget, *, exact: bool,
                 quality: dict[Node, MediaQuality] | None = None) -> None:
        super().__init__(parent)
        self.unit, self.exact = unit, exact
        self.quality = quality or {}
        self.group = QPersistentModelIndex(index.parent())
        self.count = index.model().rowCount(index.parent())
        self.choice = QPersistentModelIndex()
        self.setWindowTitle(tr("group_compare"))
        fit_window(self, 820, 570)
        layout = QVBoxLayout(self)
        hint = QLabel(index.parent().data(Qt.ToolTipRole) or index.parent().data())
        hint.setTextFormat(Qt.PlainText)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self._build_suggestions(layout)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        members = QHBoxLayout(content)
        self.left = _Member(self, "group_left", 0)
        self.right = _Member(self, "group_right", index.row() or 1)
        members.addWidget(self.left, 1)
        members.addWidget(self.right, 1)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        index.model().modelAboutToBeReset.connect(self.cancel)

    def _build_suggestions(self, layout: QVBoxLayout) -> None:
        self.strategy = QComboBox()
        self.strategy.setAccessibleName(tr("dupe_suggest"))
        for key in ("oldest", "newest", "drive", "folder", "resolution", "metadata", "created", "detail"):
            if key == "detail" and not any(q.detail for q in self.quality.values()):
                continue
            if key not in ("resolution", "metadata") or self.quality:
                self.strategy.addItem(tr("dupe_" + key), key)
        self.suggest = QPushButton(tr("dupe_suggest"))
        self.suggest.setAutoDefault(False)
        self.suggest.clicked.connect(self._show_suggestion)
        self.zoom = QSpinBox()
        self.zoom.setRange(50, 400)
        self.zoom.setSingleStep(25)
        self.zoom.setValue(100)
        self.zoom.setPrefix(tr("dupe_zoom") + " ")
        self.zoom.setSuffix("%")
        self.zoom.valueChanged.connect(lambda value: (self.left.zoom(value), self.right.zoom(value)))
        layout.addWidget(DialogRow(self.strategy, self.suggest, self.zoom, stretch=0))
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
        self.location.setVisible(self.strategy.currentData() in ("folder", "drive"))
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
        strategy = self.strategy.currentData()
        selected = recommend(files, strategy, self.path.text(), self.quality)
        self.notice.setVisible(selected is None)
        if selected is not None:
            position = files.index(selected) + 1
            if self.right.position.value() == position:
                self.right.position.setValue(1 if position != 1 else 2)
            self.left.position.setValue(position)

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
        for member in (self.left, self.right):
            member.preview.set_node(None, active=False)
            member.preview.stop(wait=wait)

    def done(self, result: int) -> None:
        if not self.defer_done(result):
            super().done(result)
