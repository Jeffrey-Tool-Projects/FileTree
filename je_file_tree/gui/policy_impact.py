"""Read-only per-rule previews built from the same snapshot as the policy totals."""

from __future__ import annotations

from dataclasses import dataclass
import threading

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHeaderView, QLabel, QLineEdit, QTableView, QWidget,
)

from je_file_tree.core.advice import MANAGED, PROTECTED, Adviser
from je_file_tree.core.cleanup import CleanupGroup, RuleDetails
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.protected import protected_places
from je_file_tree.gui.cleanup_text import explanation, title
from je_file_tree.gui.dialog_cards import dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window

_PATH_COLUMN = 2


@dataclass(frozen=True, slots=True)
class RuleImpact:
    """The ordered union of both policy results. Keep paths lazy, even for very large scans."""

    before: CleanupGroup | None
    after: CleanupGroup | None
    paths: list[tuple[Node, str]]


def compare_rules(before: list[CleanupGroup], after: list[CleanupGroup],
                  cancel: threading.Event) -> dict[str, RuleImpact]:
    """Retain reclassified entries in the affected rules even when the overall totals are equal."""
    old = {group.key: group for group in before}
    new = {group.key: group for group in after}
    changes = {}
    for key in old.keys() | new.keys():
        if cancel.is_set():
            return {}
        remaining = set(old[key].nodes) if key in old else set()
        paths = []
        if key in new:
            for node in new[key].nodes:
                if cancel.is_set():
                    return {}
                paths.append((node, "policy_change_same" if node in remaining else "policy_change_plus"))
                remaining.discard(node)
        if remaining:
            paths.extend((node, "policy_change_minus") for node in old[key].nodes if node in remaining)
        changes[key] = RuleImpact(old.get(key), new.get(key), paths)
    return changes


def total(group: CleanupGroup | None, unit: str) -> str:
    """Show measured zero separately from a missing preview."""
    count, size = (len(group.nodes), group.size) if group is not None else (0, 0)
    return tr("policy_total", count=format_count(count), size=format_size(size, unit))


def risk_label(key: str, details: RuleDetails, kind: str = "") -> str:
    """Path-specific restrictions take priority over the underlying cache classification."""
    if kind == MANAGED:
        return tr("policy_grade", grade="E", label=tr("advice_managed"))
    if kind == PROTECTED:
        return tr("policy_grade", grade="D", label=tr("advice_protected"))
    if details.level == "confirm":
        return tr("policy_grade", grade="B", label=tr("cleanup_risk_confirm"))
    if details.risk == "manual":
        return tr("policy_grade", grade="C", label=tr("review_risk_manual"))
    if key in ("browser_cache", "app_caches"):
        return tr("policy_grade", grade="B", label=tr("policy_download"))
    return tr("policy_grade", grade="A", label=tr("review_risk_low"))


class ImpactModel(QAbstractTableModel):
    """Render paths only as they scroll into view."""

    _headers = ("policy_change", "review_logical_size", "column_path", "review_risk")

    def __init__(self, impact: RuleImpact, unit: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._impact, self._unit = impact, unit
        self._adviser = Adviser(protected_places())

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        """Number of entries in the comparison."""
        return 0 if parent is not None and parent.isValid() else len(self._impact.paths)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        """Change, logical size, full path and risk."""
        return 0 if parent is not None and parent.isValid() else len(self._headers)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> str | None:
        """Translated header labels."""
        if orientation == Qt.Horizontal and role == Qt.DisplayRole and 0 <= section < len(self._headers):
            return tr(self._headers[section])
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> str | None:
        """Format individual visible cells."""
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        node, change = self._impact.paths[index.row()]
        if index.column() == 0:
            return tr(change)
        if index.column() == 1:
            return format_size(node.size, self._unit)
        if index.column() == _PATH_COLUMN:
            return node.path
        group = self._impact.before if change == "policy_change_minus" else self._impact.after
        if group is None:
            return None
        return risk_label(group.key, group.details, self._adviser.advice(node).kind)


class ImpactDialog(QDialog):
    """Inspect a rule's proposed and withdrawn paths without offering any file operation."""

    def __init__(self, key: str, details: RuleDetails, impact: RuleImpact, unit: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(title(key))
        fit_window(self, 900, 540)
        body = dialog_body(self)
        rule = QLabel(explanation(key, details))
        rule.setTextFormat(Qt.PlainText)
        rule.setWordWrap(True)
        body.addWidget(rule)
        self.table = QTableView()
        self.table.setModel(ImpactModel(impact, unit, self))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setTextElideMode(Qt.ElideMiddle)
        self.table.setAccessibleName(tr("policy_impact"))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_PATH_COLUMN, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setResizeContentsPrecision(0)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setAccessibleName(tr("column_path"))
        self.table.selectionModel().currentRowChanged.connect(
            lambda index, _previous: self.path.setText(index.siblingAtColumn(_PATH_COLUMN).data()))
        self.table.setCurrentIndex(self.table.model().index(0, 0))
        body.addWidget(self.table, 1)
        body.addWidget(self.path)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        body.addWidget(close)
