"""Organize selected files with an editable rule template; preview, confirm and run as a reviewed move.

The editor builds an ``OrganizeTemplate`` (ordered rules: type groups, extensions, minimum size and age,
destination folder and grouping). Previewing runs ``prepare_organize`` on the move dialog's worker, so the
same confirmation, pause, stop, per-entry results, journal and export apply; nothing moves before the
user confirms. Templates are saved in the settings as validated JSON and can be imported and exported.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from je_file_tree.core.namespace_moves import NamespacePlan
from je_file_tree.core.node import Node
from je_file_tree.core.organize_rules import OrganizeRule, OrganizeTemplate, load_template, prepare_organize
from je_file_tree.core.type_groups import TYPE_GROUPS
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.namespace_dialog import NamespaceDialog
from je_file_tree.gui.namespace_worker import NamespacePreviewWorker, NamespaceRequest

SETTINGS_KEY = "organize_templates"
_MAX_SAVED = 64
_MAX_TEXT = 512_000
_COLUMNS = ("organize_rule", "organize_folder", "organize_group", "organize_types", "organize_extensions",
            "organize_min_mib", "organize_older_days")
_GROUPS = ("", "year", "month", "extension", "type")
MAX_FILES = 1000


def files_to_organize(nodes: Sequence[Node]) -> list[Node]:
    """Selected files, plus the files directly inside selected folders (never links), at most 1,000."""
    files: list[Node] = []
    for node in nodes:
        if node.is_link or node.error:
            continue
        candidates = node.children if node.is_dir else (node,)
        files.extend(child for child in candidates if not child.is_dir and not child.is_link and not child.error)
    return list(dict.fromkeys(files))[:MAX_FILES]


def default_template(root: str) -> OrganizeTemplate:
    """A starting point: pictures and videos by year, documents, installers and archives by type."""
    return OrganizeTemplate(tr("organize_default"), (
        OrganizeRule(tr("organize_rule_media"), root, "year", types=("images", "video")),
        OrganizeRule(tr("organize_rule_other"), root, "type",
                     types=("documents", "installers", "archives", "other")),
    ))


class TemplateStore:
    """Named templates kept in the settings as one validated JSON list; nothing is written elsewhere."""

    def __init__(self, settings: QSettings) -> None:
        self.settings = settings

    def load(self) -> list[OrganizeTemplate]:
        """Saved templates; an invalid saved value is ignored rather than trusted."""
        raw = self.settings.value(SETTINGS_KEY, "")
        if not isinstance(raw, str) or not raw or len(raw) > _MAX_TEXT:
            return []
        try:
            documents = json.loads(raw)
            if not isinstance(documents, list):
                return []
            return [load_template(json.dumps(document)) for document in documents[:_MAX_SAVED]]
        except ValueError:
            return []

    def save(self, template: OrganizeTemplate) -> None:
        """Add or replace the template with the same name."""
        kept = [saved for saved in self.load() if saved.name != template.name]
        self._write([*kept, template][-_MAX_SAVED:])

    def remove(self, name: str) -> None:
        """Forget one saved template (only the settings entry; no file is touched)."""
        self._write([saved for saved in self.load() if saved.name != name])

    def _write(self, templates: list[OrganizeTemplate]) -> None:
        text = json.dumps([json.loads(template.dumps()) for template in templates], ensure_ascii=False)
        if len(text) > _MAX_TEXT:
            raise ValueError("Too many or too large templates")
        self.settings.setValue(SETTINGS_KEY, text)


class RuleEditor(QWidget):
    """A table of rules with add, remove, reorder, and template load, save, import and export."""

    def __init__(self, store: TemplateStore, root: str, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store, self.root, self._on_change = store, root, on_change
        self.templates = QComboBox()
        self.templates.setAccessibleName(tr("organize_template"))
        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(key) for key in _COLUMNS])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setAccessibleName(tr("organize_rules"))
        self.table.setToolTip(tr("organize_types_tip", types=" ".join(TYPE_GROUPS)))
        self.table.itemChanged.connect(lambda _item: self._on_change())
        buttons = QHBoxLayout()
        self.buttons: dict[str, QPushButton] = {}
        for key, slot in (("organize_add", self.add_rule), ("organize_remove", self.remove_rule),
                          ("dash_up", lambda: self.move_rule(-1)), ("dash_down", lambda: self.move_rule(1)),
                          ("organize_save", self.save), ("organize_delete", self.delete),
                          ("organize_import", self.import_file), ("organize_export", self.export_file)):
            button = QPushButton(tr(key))
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            buttons.addWidget(button)
            self.buttons[key] = button
        self.templates.activated.connect(self._choose)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("organize_template")))
        row.addWidget(self.templates, 1)
        layout.addLayout(row)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self.name = tr("organize_default")
        self._fill_templates()
        self.show_template(default_template(root))

    def _fill_templates(self) -> None:
        self.templates.clear()
        self.templates.addItem(tr("organize_default"), None)
        for template in self.store.load():
            self.templates.addItem(template.name, template.dumps())

    def _choose(self, index: int) -> None:
        text = self.templates.itemData(index)
        self.show_template(load_template(text) if text else default_template(self.root))

    def show_template(self, template: OrganizeTemplate) -> None:
        """Fill the table from ``template``."""
        self.name = template.name
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for rule in template.rules:
            self._append(rule)
        self.table.blockSignals(False)
        self._on_change()

    def _append(self, rule: OrganizeRule) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        values = (rule.name, rule.directory, "", " ".join(rule.types), " ".join(rule.extensions),
                  str(rule.min_size >> 20), str(rule.older_days))
        for column, value in enumerate(values):
            self.table.setItem(row, column, QTableWidgetItem(value))
        combo = QComboBox()
        for key in _GROUPS:
            combo.addItem(tr("batch_group_" + (key or "none")), key)
        combo.setCurrentIndex(_GROUPS.index(rule.group_by))
        combo.currentIndexChanged.connect(lambda _index: self._on_change())
        self.table.setCellWidget(row, 2, combo)

    def template(self) -> OrganizeTemplate:
        """The edited template; ValueError names the first invalid rule."""
        rules = []
        for row in range(self.table.rowCount()):
            def text(column: int, row: int = row) -> str:
                item = self.table.item(row, column)
                return item.text().strip() if item is not None else ""

            try:
                megabytes, days = int(text(5) or 0), int(text(6) or 0)
            except ValueError as error:
                raise ValueError(tr("organize_invalid", row=row + 1)) from error
            extensions = tuple(dict.fromkeys(("." + word.lstrip(".")).casefold() for word in text(4).split()))
            try:
                rules.append(OrganizeRule(text(0), text(1), self.table.cellWidget(row, 2).currentData(),
                                          tuple(text(3).split()), extensions, max(0, megabytes) << 20, days))
            except ValueError as error:
                raise ValueError(tr("organize_invalid", row=row + 1)) from error
        return OrganizeTemplate(self.name, tuple(rules))

    def add_rule(self) -> None:
        """A new rule sending every file to the scanned folder until edited."""
        self._append(OrganizeRule(tr("organize_new_rule"), self.root))
        self._on_change()

    def remove_rule(self) -> None:
        """Remove the selected rule."""
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self._on_change()

    def move_rule(self, step: int) -> None:
        """Move the selected rule up or down; order decides which rule takes a file."""
        row = self.table.currentRow()
        try:
            template = self.template()
        except ValueError:
            return
        target = row + step
        if not 0 <= row < len(template.rules) or not 0 <= target < len(template.rules):
            return
        rules = list(template.rules)
        rules[row], rules[target] = rules[target], rules[row]
        self.show_template(OrganizeTemplate(template.name, tuple(rules)))
        self.table.setCurrentCell(target, 0)

    def save(self) -> None:
        """Save under a name in the settings."""
        name, accepted = QInputDialog.getText(self, tr("organize_save"), tr("organize_template"), text=self.name)
        if not accepted or not name.strip():
            return
        try:
            template = self.template()
            self.store.save(OrganizeTemplate(name.strip(), template.rules))
        except ValueError as error:
            QMessageBox.warning(self, tr("organize_save"), str(error))
            return
        self.name = name.strip()
        self._fill_templates()
        self.templates.setCurrentIndex(self.templates.findText(self.name))

    def delete(self) -> None:
        """Forget the chosen saved template."""
        if self.templates.currentData():
            self.store.remove(self.templates.currentText())
            self._fill_templates()

    def import_file(self) -> None:
        """Load a template file after strict validation; the table shows it for review."""
        path, _ = QFileDialog.getOpenFileName(self, tr("organize_import"), "", "JSON (*.json)")
        if not path:
            return
        try:
            if os.path.getsize(path) > _MAX_TEXT:
                raise ValueError(tr("organize_too_large"))
            with open(path, encoding="utf-8") as stream:
                self.show_template(load_template(stream.read()))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, tr("organize_import"), str(error))

    def export_file(self) -> None:
        """Write the edited template as JSON through a temporary sibling."""
        path, _ = QFileDialog.getSaveFileName(self, tr("organize_export"), "organize.json", "JSON (*.json)")
        if not path:
            return
        from je_file_tree.core.export import _atomic_file  # noqa: PLC0415 - shared atomic writer

        try:
            text = self.template().dumps()
            with _atomic_file(path, encoding="utf-8") as stream:
                stream.write(text)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, tr("organize_export"), str(error))


class _OrganizePreview(NamespacePreviewWorker):
    def _prepare(self, request: NamespaceRequest) -> NamespacePlan | None:
        return prepare_organize(request.root, request.nodes, request.pattern, collision=request.collision,
                                cancel=self.cancel)


class OrganizeDialog(NamespaceDialog):
    """The move dialog with a rule editor in place of one destination."""

    def __init__(self, root: Node, nodes: Sequence[Node], unit: str, parent: QWidget, settings: QSettings) -> None:
        self.editor: RuleEditor | None = None
        super().__init__(root, files_to_organize(nodes), unit, parent, rename=False)
        self.setWindowTitle(tr("menu_organize"))
        self.hint.setText(tr("organize_hint"))
        for widget in (self.destination, self.browse, self.group_by):
            widget.hide()
        self.editor = RuleEditor(TemplateStore(settings), root.path or "", self._invalidate, self)
        layout = self.layout()
        layout.insertWidget(layout.indexOf(self.panes), self.editor, 1)
        self._query()

    def _query(self) -> None:
        if self.editor is None:
            return  # the base constructor previews before the editor exists
        try:
            template = self.editor.template()
        except ValueError as error:
            self.plan = None
            self.model.set_rows([])
            self.apply_button.setEnabled(False)
            self._failed(str(error))
            return
        if not self.nodes:
            self._failed(tr("organize_no_files"))
            return
        self._template = template
        super()._query()

    def _apply(self) -> None:
        super()._apply()
        if self.operation is not None and self.editor is not None:
            self.editor.setEnabled(False)  # the confirmed plan is fixed; editing would not change it

    def _preview_worker(self, request: NamespaceRequest) -> NamespacePreviewWorker:
        organize = NamespaceRequest(request.root, request.nodes, None, self._template, request.collision)
        return _OrganizePreview(organize, self)
