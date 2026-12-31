"""Preview growth limits against a saved scan without touching the source disks."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

from PySide6.QtCore import QSignalBlocker, Qt, Slot
from PySide6.QtGui import QResizeEvent, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QSizePolicy, QTableView, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from je_file_tree.core.change_page import growth_reason
from je_file_tree.core.compare import SavedScan, folder_key
from je_file_tree.core.formatting import format_change, format_count, format_size
from je_file_tree.core.export import ReportInput
from je_file_tree.core.growth import GrowthCheck, GrowthRule, summarize_growth
from je_file_tree.core.growth_input import GrowthInputError, parse_limits
from je_file_tree.core.node import PACE_EVERY
from je_file_tree.gui.delegates import PathTailDelegate
from je_file_tree.gui.growth_editor import LimitEditor
from je_file_tree.gui.growth_files import LimitFileButton, LimitFileWorker, LoadedLimits, LoadLimits, SaveLimits
from je_file_tree.gui.growth_navigation import RuleNavigator
from je_file_tree.gui.growth_selection import BatchLimitsDialog, insertable
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.live_growth import GrowthLookup, GrowthResult, LiveTarget, evaluate
from je_file_tree.gui.report_output import ReportInputs, choose_report
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import Column, _TableModel, display_path
from je_file_tree.gui.text_scale import compact_rows, text_scaled
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog
from je_file_tree.report_files import change_labels

_INLINE_CHARACTERS = 8192


@dataclass(frozen=True, slots=True)
class GrowthPreview:
    """Keep the user's text and the measurements for one comparison."""

    text: str = ""
    checks: tuple[GrowthCheck, ...] = ()
    rules: tuple[GrowthRule, ...] = ()
    inputs: tuple[ReportInput, ...] = ()

    def summary(self) -> str:
        """Count unverified limits separately from successful and failed checks."""
        counts = summarize_growth(self.checks)
        return tr("saved_limit_stats", count=format_count(counts.checked), over=format_count(counts.exceeded),
                  unknown=format_count(counts.unknown))


def _label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class _DraftStatus(QLabel):
    """Let guidance wrap while keeping arbitrarily long file names on one line."""

    def __init__(self) -> None:
        super().__init__()
        self._file_message = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setAccessibleName(tr("comparison_status"))
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def describe(self, text: str, *, file: bool = False) -> None:
        """Keep the full message available to assistive technology and pointer users."""
        self._file_message = text if file else ""
        self.setAccessibleDescription(text)
        self.setToolTip(f"<p>{escape(text)}</p>" if file else "")
        self.setWordWrap(not file)
        if file:
            self._fit()
        else:
            self.setText(text)

    def _fit(self) -> None:
        display = " ".join(self._file_message.splitlines())
        self.setText(self.fontMetrics().elidedText(display, Qt.TextElideMode.ElideMiddle, self.contentsRect().width()))

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt
        super().resizeEvent(event)
        if self._file_message and event.oldSize().width() != event.size().width():
            self._fit()


def _scope(row: GrowthCheck) -> str:
    return display_path(row.path) or tr("changes_whole_scan")


def _size(value: int | None, row: GrowthCheck, absent: str) -> str:
    if value is None:
        return tr("budget_unknown" if row.reason else absent)
    return format_size(value)


class _GrowthModel(_TableModel[GrowthCheck]):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._labels = change_labels(current_language())

    def _result(self, row: GrowthCheck) -> str:
        if row.reason:
            return tr("budget_unknown") + " · " + growth_reason(row.reason, self._labels)
        if row.over_by:
            return tr("budget_over") + " · " + format_size(row.over_by)
        return tr("budget_within")

    def build_columns(self) -> Sequence[Column[GrowthCheck]]:
        """Put results first so a narrow window still shows what needs attention."""
        return (
            Column("column_path", _scope, _scope, tip=lambda row: "<p>" + escape(_scope(row)) + "</p>"),
            Column("budget_status", self._result, self._result, tip=self._result),
            Column("budget_limit", lambda row: format_size(row.limit), lambda row: row.limit, True,
                   tip=lambda row: format_size(row.limit, "B")),
            Column("column_change", lambda row: format_change(row.change) if row.change is not None else
                   tr("budget_unknown"), lambda row: row.change, True,
                   tip=lambda row: format_change(row.change, "B") if row.change is not None else self._result(row)),
            Column("column_before", lambda row: _size(row.before_bytes, row, "changes_new"),
                   lambda row: row.before_bytes, True),
            Column("saved_after", lambda row: _size(row.after_bytes, row, "changes_gone"),
                   lambda row: row.after_bytes, True),
        )


class SavedGrowthDialog(WorkerDialog):
    """Check complete scopes using saved indexes or a background lookup of live folders."""

    def __init__(self, before: SavedScan, after: SavedScan | LiveTarget, saved: GrowthPreview, parent: QWidget,
                 *, selected: str | tuple[str, ...] = (), sources: ReportInputs = ()) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("delta_growth"))
        self._before, self._after = before, after
        self._lookup = GrowthLookup(before, after, self)
        self._lookup.ready.connect(self._show_checks)
        self._lookup.failed.connect(self._failed)
        self._lookup.invalid.connect(self._invalid)
        self._closed = False
        self._valid = True
        self._transfer: LimitFileWorker | None = None
        self._sources = sources + tuple(scan.source for scan in (before, after)
                                        if isinstance(scan, SavedScan) and scan.source is not None)
        paths = (selected,) if isinstance(selected, str) else selected
        self._selected = paths[0] if len(paths) == 1 else ""
        self._many = paths if len(paths) > 1 else ()
        self._batch: BatchLimitsDialog | None = None
        self.preview = saved
        self.reverse: tuple[GrowthCheck, ...] = ()
        self._inputs = saved.inputs
        combined = before.root is None
        hint = tr("saved_limit_combined" if combined else "saved_limit_hint")
        self.editor = LimitEditor()
        self.editor.setTabChangesFocus(True)
        self.editor.setAccessibleName(self.windowTitle())
        self.editor.setAccessibleDescription(hint)
        self.editor.setPlaceholderText("1GiB" if combined else "1GiB\ndist=200MiB")
        self.editor.load(saved.text)
        self.insert = QPushButton(tr("growth_batch" if self._many else "saved_limit_insert"))
        self.insert.setAutoDefault(False)
        self.insert.setVisible(not combined and (bool(self._many) or insertable(self._selected)))
        self.insert.clicked.connect(self._insert_folder)
        self.model = _GrowthModel(self)
        self.table = self._table()
        # Wait for Qt to apply all content widths before measuring the remaining space.
        header = self.table.horizontalHeader()
        header.geometriesChanged.connect(self._fit_path, Qt.ConnectionType.QueuedConnection)
        header.sectionResized.connect(self._fit_path, Qt.ConnectionType.QueuedConnection)
        self.status = _DraftStatus()
        layout = QVBoxLayout(self)
        layout.addWidget(_label(hint))
        layout.addWidget(self.editor, 1)
        layout.addWidget(self.insert, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.status)
        layout.addWidget(self.table, 2)
        layout.addWidget(_label(tr("live_limit_note" if isinstance(after, LiveTarget) else "saved_limit_note")))
        layout.addLayout(self._buttons())
        self.editor.textChanged.connect(self._refresh)
        self._display()
        self.editor.setFocus()
        fit_window(self, 820, 510)

    def _buttons(self) -> QHBoxLayout:
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.files = LimitFileButton(self)
        self.files.load.triggered.connect(self._open)
        self.files.save.triggered.connect(self._save)
        self.navigation = RuleNavigator(self.editor, self.table, self.files.menu())
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText(tr("saved_apply"))
        self.apply.setDefault(True)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setText(tr("date_cancel"))
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.files)
        row.addStretch(1)
        row.addWidget(buttons)
        return row

    def _table(self) -> QTableView:
        table = QTableView()
        table.setModel(self.model)
        table.setAccessibleName(tr("delta_growth"))
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setTabKeyNavigation(False)
        table.setWordWrap(False)
        table.setItemDelegateForColumn(0, PathTailDelegate(table))
        table.verticalHeader().hide()
        compact_rows(table)
        header = table.horizontalHeader()
        header.setResizeContentsPrecision(40)
        header.setMinimumSectionSize(text_scaled(78))
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        install_copy(table)
        return table

    @Slot()
    def _fit_path(self) -> None:
        """Give spare width to paths, allowing the path column to shrink after a large window is resized."""
        table = self.table
        others = sum(table.columnWidth(index) for index in range(1, self.model.columnCount()))
        minimum = max(text_scaled(106), table.fontMetrics().horizontalAdvance(tr("changes_whole_scan")) + 10)
        width = max(minimum, table.viewport().width() - others)
        if width != table.columnWidth(0):
            table.setColumnWidth(0, width)

    def _insert_folder(self) -> None:
        if self._closed or not self.insert.isEnabled() or self._batch or self._transfer or self.insert.isHidden():
            return
        if self._many:
            draft = self.preview
            self._batch = dialog = BatchLimitsDialog(self._many, draft.rules, draft.text, self)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.finished.connect(lambda result: self._batch_done(draft, result))
            dialog.open()
            return
        key = folder_key(self._selected)
        for index, rule in enumerate(self.preview.rules):
            if folder_key(rule.path) == key:
                self.navigation.edit_size(index)
                return
        self._append(self._selected + "=")

    def _batch_done(self, draft: GrowthPreview, result: int) -> None:
        dialog, self._batch = self._batch, None
        if (result == self.DialogCode.Accepted and dialog is not None and not self._closed and
                self._transfer is None and self._valid and self.preview is draft):
            self._append(dialog.lines())

    def _append(self, lines: str) -> None:
        self.editor.moveCursor(QTextCursor.MoveOperation.End)
        separator = "\n" if self.editor.textCursor().positionInBlock() else ""
        self.editor.insertPlainText(separator + lines)
        self.editor.setFocus()

    def _refresh(self) -> None:
        if self._closed:
            return
        if self._transfer is not None:
            self._transfer.cancel.set()
            return
        text = self.editor.source()
        self._lookup.stop()
        self._valid = False
        self.apply.setEnabled(False)
        self.insert.setEnabled(False)
        self.files.available(read=False, write=False)
        self.navigation.reset()
        self.preview = GrowthPreview()
        self.reverse = ()
        self.model.set_rows(())
        if self.editor.blockCount() > PACE_EVERY or len(text) > _INLINE_CHARACTERS:
            self._lookup.request(text)
            self.status.describe(tr("changes_running"))
            return
        try:
            rules = tuple(parse_limits(text, combined=self._before.root is None))
        except GrowthInputError as error:
            self._invalid(error)
            return
        if isinstance(self._after, LiveTarget) and rules:
            # A new folder can be added while a small, already parsed draft waits
            # for its live measurements. Existing rows need the finished table.
            if self._selected:
                key = folder_key(self._selected)
                self.insert.setEnabled(all(folder_key(rule.path) != key for rule in rules))
            self._lookup.request(rules)
            self.status.describe(tr("changes_running"))
        else:
            self._show_checks(evaluate(self._before, self._after, rules))

    def _invalid(self, error: GrowthInputError) -> None:
        if not self._closed:
            self.files.available(read=True, write=False)
            self.navigation.reset(error=error.line)
            self.status.describe(tr("saved_limit_" + error.reason, line=error.line))

    def _show_checks(self, result: GrowthResult) -> None:
        if self._closed:
            return
        self.preview = GrowthPreview(self.editor.source(), result.checks, result.rules, self._inputs)
        self.reverse = result.reverse
        self._display()

    def _display(self) -> None:
        self.status.describe(self.preview.summary())
        self.model.set_rows(self.preview.checks)
        self.navigation.reset(self.preview.rules, self.preview.checks)
        self._valid = True
        self.apply.setEnabled(True)
        self.insert.setEnabled(True)
        self.files.available(read=True, write=bool(self.preview.rules))

    def _failed(self, reason: str) -> None:
        if not self._closed:
            self.files.available(read=True, write=False)
            self.status.describe(tr("compare_error", reason=reason))

    def _open(self) -> None:
        if self._closed or not self.files.load.isEnabled():
            return
        revision = self.editor.document().revision()
        path, _ = QFileDialog.getOpenFileName(self, tr("growth_open"), "", tr("growth_filter"))
        if path and isValid(self) and not self._closed and self.editor.document().revision() == revision:
            self._start_file(path, LoadLimits(self._before, self._after))

    def _save(self) -> None:
        if self._closed or not self.files.save.isEnabled():
            return
        draft = self.preview
        path, peers = choose_report(self, tr("growth_save"), "growth-limits.txt", tr("growth_filter"))
        if path and isValid(self) and not self._closed and self.preview is draft:
            self._start_file(path, SaveLimits(draft.text, self._sources + draft.inputs + peers))

    def _start_file(self, path: str, task: LoadLimits | SaveLimits) -> None:
        if self._transfer is not None:
            return
        self.editor.setReadOnly(True)
        self.insert.setEnabled(False)
        self.apply.setEnabled(False)
        self.files.available(read=False, write=False)
        self.navigation.busy(True)
        if isinstance(task, LoadLimits):
            self.status.describe(tr("growth_reading"))
        else:
            self.status.describe(tr("export_running", path=path), file=True)
        self._transfer = worker = LimitFileWorker(path, task, self)
        worker.finished.connect(self._file_done)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    @Slot()
    def _file_done(self) -> None:
        worker, self._transfer = self._transfer, None
        if self._closed or worker is None:
            return
        self.editor.setReadOnly(False)
        self.insert.setEnabled(self._valid)
        self.apply.setEnabled(self._valid)
        self.files.available(read=True, write=bool(self.preview.rules))
        self.navigation.busy(False)
        if worker.cancel.is_set():
            self._refresh()
        elif worker.loaded is not None:
            self._replace_draft(worker.loaded)
        elif worker.saved:
            self.status.describe(tr("growth_saved", path=worker.path), file=True)
        elif worker.invalid is not None:
            reason = tr("saved_limit_" + worker.invalid.reason, line=worker.invalid.line)
            self.status.describe(tr("growth_file_error", reason=reason))
        else:
            self.status.describe(tr(worker.error_key, reason=worker.reason), file=bool(worker.reason))

    def _replace_draft(self, loaded: LoadedLimits) -> None:
        # A single undo restores the previous draft, including one that was not valid yet.
        with QSignalBlocker(self.editor):
            self.editor.load(loaded.text, undoable=True)
        if loaded.source not in self._inputs:
            self._inputs += (loaded.source,)
        self._show_checks(loaded.result)
        self.status.describe(f"{self.preview.summary()}   {tr('growth_loaded')}")
        self.editor.setFocus()

    def shutdown(self, *, wait: bool = True) -> None:
        """Cancel queued and active lookups when the owner closes or replaces its scan."""
        self._closed = True
        if self._batch is not None:
            self._batch.reject()
        self.navigation.busy(True)
        self._lookup.stop(wait=wait)
        if self._transfer is not None:
            self._transfer.cancel.set()
            if wait:
                wait_for(self._transfer)

    def done(self, result: int) -> None:
        """Finish closing only after any live lookup has stopped reading the tree."""
        if result == self.DialogCode.Accepted and (not self.apply.isEnabled() or self._batch is not None):
            if not self._closed:
                return
            result = self.DialogCode.Rejected
        if not self.defer_done(result):
            super().done(result)
