"""Edit declarative clean-up policy and preview its effect without filesystem actions."""

from __future__ import annotations

import heapq
import os
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QSettings, QSignalBlocker, QThread, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QWidget,
)

from je_file_tree.core.cache_retention import PRODUCTS
from je_file_tree.core.cleanup import DETAILS, RULES, RuleDetails
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting, SuggestionFilter, load_policy
from je_file_tree.core.cleanup_risk import find_reviewable
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.custom_rules import CustomRule
from je_file_tree.core.formatting import format_count, format_size, format_time
from je_file_tree.core.node import Node
from je_file_tree.gui.cleanup_hits import last_hit
from je_file_tree.gui.cleanup_text import explanation, title
from je_file_tree.gui.custom_rules_dialog import CustomRulesDialog
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.policy_impact import ImpactDialog, RuleImpact, compare_rules, risk_label, total
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.worker_lifecycle import WorkerDialog
from je_file_tree.gui.window_fit import fit_window

_IMPORT_LIMIT = 256_000


@dataclass(frozen=True, slots=True)
class PolicyPreview:
    """Combined change totals and per-rule results from one captured time."""

    added: int
    size: int
    removed: int
    removed_size: int
    complete: bool
    samples: list[str]
    impacts: dict[str, RuleImpact]


class PolicyPreviewWorker(QThread):
    """Compare two policies over one tree, sharing its coverage survey and cancellation flag."""

    ready = Signal(object)

    def __init__(self, root: Node, before: CleanupPolicy, after: CleanupPolicy, parent: QWidget) -> None:
        super().__init__(parent)
        self._root, self._before, self._after = root, before, after
        self._cancel = threading.Event()

    def stop(self) -> None:
        """Cancel both candidate walks; stopped previews never authorize Save."""
        self._cancel.set()

    def run(self) -> None:
        """Emit counts and logical bytes added/removed relative to the previous policy."""
        coverage = coverage_of(self._root, cancel=self._cancel)
        if coverage is None:
            return
        now = time.time()
        before = find_reviewable(self._root, policy=self._before, coverage=coverage, cancel=self._cancel, now=now)
        if before is None:
            return
        after = find_reviewable(self._root, policy=self._after, coverage=coverage, cancel=self._cancel, now=now)
        if after is None or self._cancel.is_set():
            return
        old = {node for group in before for node in group.nodes}
        new = {node for group in after for node in group.nodes}
        added, removed = new - old, old - new
        samples = [f"{sign} {node.path}" for sign, change in (("+", added), ("−", removed))
                   for node in heapq.nlargest(3, change, key=lambda n: n.size)]
        impacts = compare_rules(before, after, self._cancel)
        if not self._cancel.is_set():
            self.ready.emit(PolicyPreview(len(added), sum(node.size for node in added), len(removed),
                                          sum(node.size for node in removed), coverage.complete, samples, impacts))


class CleanupPolicyDialog(WorkerDialog):
    """A policy editor whose Save button requires a current read-only preview."""

    def __init__(self, policy: CleanupPolicy, root: Node | None, unit: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_cleanup_policy"))
        fit_window(self, 1080, 780)
        self._before, self._root, self._unit = policy, root, unit
        self._current: PolicyPreviewWorker | None = None
        self._running: set[PolicyPreviewWorker] = set()
        self._previewed: CleanupPolicy | None = None
        self._impacts: dict[str, RuleImpact] = {}
        self._keys = list(DETAILS)
        self._patterns: dict[str, str] = {}
        self._details: dict[str, RuleDetails] = dict(DETAILS)
        self.table = QTableWidget(len(DETAILS), 7)
        self.table.setAccessibleName(tr("policy_catalogue"))
        self.table.setHorizontalHeaderLabels([tr(key) for key in ("policy_enabled", "review_rule", "policy_age",
                                                                  "review_risk", "policy_before", "policy_after",
                                                                  "policy_last_hit")])
        for column, width in enumerate((88, 270, 155, 135, 175, 175, 200)):
            self.table.setColumnWidth(column, text_scaled(width))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(text_scaled(140))
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self._controls: dict[str, tuple[QCheckBox, QSpinBox]] = {}
        self.exclusions = QPlainTextEdit()
        self.exclusions.setMaximumHeight(100)
        self.preview_status = QLabel(tr("policy_preview_needed"))
        self.preview_status.setWordWrap(True)
        self.samples = QPlainTextEdit()
        self.samples.setReadOnly(True)
        self.samples.setAccessibleName(tr("policy_preview"))
        self.samples.setMaximumHeight(text_scaled(105))
        self.samples.hide()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.preview_button = QPushButton(tr("policy_preview"))
        self.preview_button.clicked.connect(self.preview)
        self.import_button = QPushButton(tr("policy_import"))
        self.import_button.clicked.connect(self._import)
        self._custom: tuple[CustomRule, ...] = ()
        self.custom_button = QPushButton()
        self.custom_button.clicked.connect(self._edit_custom)
        self._layout()
        self._build_rows()
        self._load(policy)
        self.table.currentCellChanged.connect(self._sync_impact)
        self.table.cellDoubleClicked.connect(self._show_paths)
        self.table.setCurrentCell(0, 1)
        self.exclusions.textChanged.connect(self._changed)
        self.ignore_extensions.textChanged.connect(self._changed)
        for control in (self.min_size, self.keep_newest):
            control.valueChanged.connect(self._changed)
        self._changed()

    def _layout(self) -> None:
        layout = dialog_body(self)
        hint = QLabel(tr("policy_hint") + " " + tr("cache_time"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(tr("policy_find"))
        self.search.setPlaceholderText(tr("policy_find"))
        self.search.textChanged.connect(self._filter)
        self.version = QPushButton(tr("policy_version") + " · 2026.12.16")
        self.version.clicked.connect(lambda: QMessageBox.information(self, tr("policy_version"), tr("policy_notes")))
        self.paths = QPushButton(tr("policy_impact"))
        self.paths.clicked.connect(lambda: self._show_paths(self.table.currentRow()))
        layout.addWidget(DialogRow(self.search, self.version, self.paths, stretch=0))
        layout.addWidget(self.table, 1)
        self._app_days: dict[str, int] = {}
        self.product = QComboBox()
        self.product.addItems(PRODUCTS)
        self.product.setAccessibleName(tr("policy_cache_product"))
        self.product_age = QSpinBox()
        self.product_age.setRange(-1, 36500)
        self.product_age.setSpecialValueText(tr("policy_inherit"))
        self.product_age.setAccessibleName(tr("policy_age"))
        self.product.currentTextChanged.connect(self._show_age)
        self.product_age.valueChanged.connect(self._edit_age)
        self.product_label = QLabel(tr("policy_cache_product"))
        self.product_label.setBuddy(self.product)
        layout.addWidget(DialogRow(self.product_label, self.product, QLabel(tr("policy_age")), self.product_age,
                                   stretch=1))
        self.product_summary = QLabel()
        self.product_summary.setWordWrap(True)
        layout.addWidget(self.product_summary)
        exclusions_label = QLabel(tr("policy_exclusions"))
        exclusions_label.setWordWrap(True)
        layout.addWidget(exclusions_label)
        layout.addWidget(self.exclusions)
        layout.addWidget(self._filter_row())
        self.export_button = QPushButton(tr("policy_export"))
        self.export_button.clicked.connect(self._export)
        self.defaults = QPushButton(tr("policy_restore_builtins"))
        self.defaults.clicked.connect(self._defaults)
        layout.addWidget(DialogRow(self.custom_button, self.defaults, self.import_button, self.export_button))
        layout.addWidget(self.preview_status)
        layout.addWidget(self.samples)
        layout.addWidget(DialogRow(self.preview_button, self.buttons, stretch=1))

    def _filter_row(self) -> QWidget:
        """Ignored extensions, a size floor in MiB and the newest entries kept per rule."""
        self.ignore_extensions = QLineEdit()
        self.ignore_extensions.setPlaceholderText(".psd .blend")
        self.ignore_extensions.setAccessibleName(tr("policy_filter_extensions"))
        self.ignore_extensions.setToolTip(tr("policy_filter_extensions_tip"))
        self.min_size = QSpinBox()
        self.min_size.setRange(0, 1_048_576)
        self.min_size.setSuffix(" MiB")
        self.min_size.setAccessibleName(tr("policy_filter_min_size"))
        self.keep_newest = QSpinBox()
        self.keep_newest.setRange(0, 1000)
        self.keep_newest.setAccessibleName(tr("policy_filter_keep_newest"))
        self.keep_newest.setToolTip(tr("policy_filter_keep_newest_tip"))
        return DialogRow(QLabel(tr("policy_filter_extensions")), self.ignore_extensions,
                         QLabel(tr("policy_filter_min_size")), self.min_size,
                         QLabel(tr("policy_filter_keep_newest")), self.keep_newest, stretch=1)

    def _filters(self) -> SuggestionFilter:
        words = self.ignore_extensions.text().replace(",", " ").split()
        extensions = tuple(dict.fromkeys(("." + word.lstrip(".")).casefold() for word in words))
        return SuggestionFilter(extensions, self.min_size.value() << 20, self.keep_newest.value())

    def show_hits(self, settings: QSettings) -> None:
        """Snapshot all built-in timestamps when opening the editor. Previews never change them."""
        for row, key in enumerate(DETAILS):
            self._cell(row, 6, format_time(last_hit(settings, key)) or "—", tr("policy_hit_scope"))

    def _build_rows(self) -> None:
        for rule in RULES:
            names = (*rule.folders, *rule.files, *rule.beside, rule.in_folder or "")
            self._patterns[rule.key] = self._patterns.get(rule.key, "") + " " + " ".join(names)
        for row, key in enumerate(DETAILS):
            check, age = QCheckBox(), QSpinBox()
            age.setRange(0, 36500)
            age.setAccessibleName(tr("policy_age_for", rule=tr(f"cleanup_{key}")))
            check.setAccessibleName(tr("policy_enabled_for", rule=tr(f"cleanup_{key}")))
            self.table.setCellWidget(row, 0, check)
            self._describe(row, key, DETAILS[key])
            self.table.setCellWidget(row, 2, age)
            self._cell(row, 6, "—", tr("policy_hit_scope"))
            self._controls[key] = check, age
            check.toggled.connect(self._changed)
            age.valueChanged.connect(self._changed)

    def _cell(self, row: int, column: int, text: str, tip: str = "") -> None:
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(tip or text)
        self.table.setItem(row, column, item)

    def _describe(self, row: int, key: str, details: RuleDetails) -> None:
        self._cell(row, 1, title(key), explanation(key, details))
        self._cell(row, 3, risk_label(key, details), explanation(key, details))

    def _filter(self) -> None:
        query = self.search.text().strip().casefold()
        first = None
        for row, key in enumerate(self._keys):
            terms = (key, title(key), self._patterns.get(key, ""), self.table.item(row, 3).text())
            visible = any(query in value.casefold() for value in terms)
            self.table.setRowHidden(row, not visible)
            if visible and first is None:
                first = row
        if first is not None and (self.table.currentRow() < 0 or self.table.isRowHidden(self.table.currentRow())):
            self.table.setCurrentCell(first, 1)
        self._sync_impact()

    def _show_age(self) -> None:
        with QSignalBlocker(self.product_age):
            self.product_age.setValue(self._app_days.get(self.product.currentText(), -1))
        self.product_age.setAccessibleName(tr("policy_age_for", rule=self.product.currentText()))

    def _edit_age(self, days: int) -> None:
        name = self.product.currentText()
        if days < 0:
            self._app_days.pop(name, None)
        else:
            self._app_days[name] = days
        self._changed()

    def _defaults(self) -> None:
        self._app_days.clear()
        self._show_age()
        for key, (enabled, age) in self._controls.items():
            enabled.setChecked(True)
            age.setValue(int(DETAILS[key].minimum_age))
        self._changed()

    def _sync_impact(self) -> None:
        row = self.table.currentRow()
        self.paths.setEnabled(0 <= row < len(self._keys) and not self.table.isRowHidden(row)
                              and self._keys[row] in self._impacts)

    def _show_paths(self, row: int) -> None:
        if not 0 <= row < len(self._keys) or self.table.isRowHidden(row):
            return
        key = self._keys[row]
        impact = self._impacts.get(key)
        if impact is not None:
            dialog = ImpactDialog(key, self._details[key], impact, self._unit, self)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    def _load(self, policy: CleanupPolicy) -> None:
        self._app_days = dict(policy.app_days)
        if self._app_days:
            self.product.setCurrentText(next(iter(self._app_days)))
        self._show_age()
        for key, (check, age) in self._controls.items():
            setting = policy.setting(key)
            check.setChecked(setting.enabled)
            age.setValue(setting.minimum_age)
        self.exclusions.setPlainText("\n".join(policy.exclusions))
        self.ignore_extensions.setText(" ".join(policy.filters.ignore_extensions))
        self.min_size.setValue(policy.filters.min_size >> 20)
        self.keep_newest.setValue(policy.filters.keep_newest)
        self._show_custom(policy.custom)

    def policy(self) -> CleanupPolicy:
        """Validate every current control, including absolute path/name exclusions."""
        settings = tuple(RuleSetting(key, check.isChecked(), age.value())
                         for key, (check, age) in self._controls.items())
        paths = tuple(line.strip() for line in self.exclusions.toPlainText().splitlines() if line.strip())
        policy = CleanupPolicy(settings, paths, self._custom, tuple(sorted(self._app_days.items())),
                               self._filters())
        if len(policy.dumps()) > _IMPORT_LIMIT:
            raise ValueError("Policy exceeds the saved policy size limit")
        return policy

    def propose_exclusions(self, paths: tuple[str, ...]) -> None:
        """Preview exact paths without committing changes or turning unusual names into extra rules."""
        self._changed()
        proposed = tuple(dict.fromkeys((*self._before.exclusions, *paths)))
        if any(not os.path.isabs(path) or path.strip() != path or path.splitlines() != [path] for path in paths):
            self.preview_status.setText(tr("policy_invalid"))
            return
        self.exclusions.setPlainText("\n".join(proposed))
        if self.exclusions.toPlainText().splitlines() != list(proposed):
            self.exclusions.setPlainText("\n".join(self._before.exclusions))
            self.preview_status.setText(tr("policy_invalid"))
            return
        self.exclusions.moveCursor(QTextCursor.MoveOperation.End)
        self.preview()

    def _show_custom(self, rules: tuple[CustomRule, ...]) -> None:
        self._custom = rules
        self.custom_button.setText(tr("custom_rules_button", count=format_count(len(rules))))
        custom = {rule.key: rule for rule in (*self._before.custom, *rules)}
        active = {rule.key for rule in rules}
        self._keys = [*DETAILS, *custom]
        self.table.setRowCount(len(self._keys))
        for row, (key, rule) in enumerate(custom.items(), len(DETAILS)):
            self._patterns[key] = " ".join((*rule.folders, *rule.files, rule.in_folder or ""))
            self._details[key] = rule.rule().details
            self._describe(row, key, self._details[key])
            self._cell(row, 0, tr("policy_enabled" if key in active else "policy_change_minus"))
            self._cell(row, 2, str(rule.days))
            self._cell(row, 6, "—")
            self._cell(row, 4, "—")
            self._cell(row, 5, "—")
        self.table.resizeRowsToContents()
        self._filter()

    def _edit_custom(self) -> None:
        dialog = CustomRulesDialog(self._custom, self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._show_custom(dialog.rules())
                self._changed()
        finally:
            dialog.deleteLater()

    def _changed(self) -> None:
        self.product_summary.setText(" · ".join(f"{name} ({days})" for name, days in sorted(self._app_days.items())))
        self.product_summary.setVisible(bool(self._app_days))
        if self._current is not None:
            self._current.stop()
        self._current = None
        if self._previewed is not None:
            for row in range(len(self._keys)):
                self._cell(row, 4, "—")
                self._cell(row, 5, "—")
        self._previewed = None
        self.table.hideColumn(4)
        self.table.hideColumn(5)
        self._impacts = {}
        self._sync_impact()
        for row, (key, (_, age)) in enumerate(self._controls.items()):
            if self._details[key].minimum_age != age.value():
                self._details[key] = replace(DETAILS[key], minimum_age=age.value())
                self._describe(row, key, self._details[key])
        self.samples.hide()
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(False)
        self.preview_status.setText(tr("policy_preview_needed"))

    def preview(self) -> None:
        """Preview the editor snapshot on a worker; changed settings discard older replies."""
        self._changed()
        try:
            policy = self.policy()
        except ValueError:
            self.preview_status.setText(tr("policy_invalid"))
            return
        if self._root is None:
            self._previewed = policy
            self.preview_status.setText(tr("policy_no_scan"))
            self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(True)
            return
        worker = PolicyPreviewWorker(self._root, self._before, policy, self)
        self._current = worker
        self._running.add(worker)
        worker.ready.connect(lambda value: self._shown(worker, policy, value))
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self.preview_status.setText(tr("policy_preview_running"))
        worker.start()

    def _shown(self, worker: PolicyPreviewWorker, policy: CleanupPolicy, value: PolicyPreview) -> None:
        if self._current is None or worker is not self._current:
            return
        self._current = None
        self._previewed = policy
        self._impacts = value.impacts
        self.table.showColumn(4)
        self.table.showColumn(5)
        for row, key in enumerate(self._keys):
            impact = value.impacts.get(key)
            self._cell(row, 4, total(impact.before if impact else None, self._unit))
            self._cell(row, 5, total(impact.after if impact else None, self._unit))
        self._sync_impact()
        self.samples.setPlainText("\n".join(value.samples))
        self.samples.setVisible(bool(value.samples))
        text = tr("policy_preview_result", added=format_count(value.added), size=format_size(value.size, self._unit),
                  removed=format_count(value.removed), removed_size=format_size(value.removed_size, self._unit))
        if not value.complete:
            text += " " + tr("policy_preview_partial")
        self.preview_status.setText(text)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(True)

    def accept(self) -> None:
        """Require an unchanged, validated preview even for programmatic acceptance."""
        try:
            current = self.policy()
        except ValueError:
            self.preview_status.setText(tr("policy_invalid"))
            return
        if current == self._previewed:
            super().accept()

    def done(self, result: int) -> None:
        """Join every preview thread before closing the editor."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)

    def shutdown(self, *, wait: bool = True) -> None:
        """Cancel and join previews, including replaced workers."""
        self._current = None
        for worker in self._running.copy():
            worker.stop()
            if wait:
                wait_for(worker)

    def _import(self) -> None:
        file, _ = QFileDialog.getOpenFileName(self, tr("policy_import"), "", tr("json_filter"))
        if not file:
            return
        try:
            with Path(file).open(encoding="utf-8") as stream:
                policy = load_policy(stream.read(_IMPORT_LIMIT + 1))
            if any(path.strip() != path or path.splitlines() != [path] for path in policy.exclusions):
                raise ValueError("Exclusion does not fit a single editor line")
        except (OSError, ValueError, RecursionError):
            QMessageBox.warning(self, tr("policy_import"), tr("policy_invalid"))
            return
        self._load(policy)
        self._changed()

    def _export(self) -> None:
        try:
            data = self.policy().dumps().encode("utf-8")
        except ValueError:
            self.preview_status.setText(tr("policy_invalid"))
            return
        target, _ = QFileDialog.getSaveFileName(self, tr("policy_export"), "cleanup-policy.json", tr("json_filter"))
        if not target:
            return
        file = QSaveFile(target)
        file.setDirectWriteFallback(False)
        if file.open(QIODevice.OpenModeFlag.WriteOnly):
            if file.write(data) == len(data) and file.commit():
                return
            file.cancelWriting()
        QMessageBox.warning(self, tr("policy_export"), tr("policy_export_failed"))
