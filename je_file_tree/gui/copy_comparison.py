"""Compare two captured members side by side, without reading either unless preview is requested."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.preview_pane import PreviewPane
from je_file_tree.gui.tree_model import NODE_ROLE
from je_file_tree.gui.worker_lifecycle import WorkerDialog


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
        self.preview = PreviewPane()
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
        self.description.setPlainText("\n".join(values))
        icon = index.data(Qt.DecorationRole)
        self.image.clear()
        if isinstance(icon, QIcon):
            self.image.setPixmap(icon.pixmap(96, 96))
        self.image.setVisible(isinstance(icon, QIcon))
        self.preview.set_node(node, active=True)


class CopyComparison(WorkerDialog):
    """Only an explicit keeper button can return a decision, and only for an exact match."""

    def __init__(self, index: QModelIndex, unit: str, parent: QWidget, *, exact: bool) -> None:
        super().__init__(parent)
        self.unit, self.exact = unit, exact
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
