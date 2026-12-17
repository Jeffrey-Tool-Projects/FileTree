"""Persistent scalar cleanup results and explicitly dated free-space observations."""

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPoint, QThread, Qt, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QGridLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from je_file_tree.core.capacity import CapacityLedger
from je_file_tree.core.formatting import AUTO_UNIT, format_change, format_count, format_size, format_time
from je_file_tree.core.node import Node
from je_file_tree.core.operation_journal import BatchObservation
from je_file_tree.core.operations import MoveSummary
from je_file_tree.core.savings import Savings
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.gui.cleanup_text import batch_space
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.strings import EN
from je_file_tree.gui.trash_retry import entry_at

_MAX_REASONS = 5
_MAX_FAILED_PATHS = 20
_DETAIL_WIDTH, _DETAIL_HEIGHT = 680, 280


class _Recheck(QThread):
    """Look up failed paths in a later tree. A match never grants permission to retry a move."""

    checked = Signal(object)

    def __init__(self, root: Node, paths: tuple[str, ...], parent: QWidget) -> None:
        super().__init__(parent)
        self.root, self.paths = root, paths

    def run(self) -> None:
        found = []
        for path in self.paths:
            if self.isInterruptionRequested():
                return
            node = entry_at(self.root, path)
            found.append(node is not None and node.path == path)
        self.checked.emit(tuple(found))


class _DetailsPopup(QFrame):
    hidden = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setFrameShape(QFrame.Shape.StyledPanel)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.hidden.emit()


class CleanupCompletion(QWidget):
    """Keep one batch's scalar outcome across rescans without retaining an obsolete scan tree."""

    records_requested = Signal()
    undo_requested = Signal()
    rescan_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.unit = AUTO_UNIT
        self._summary: MoveSummary | None = None
        self._source = ""
        self._identity: tuple[int, int] | None = None
        self._before: int | None = None
        self._before_at = 0.0
        self._after_at = 0.0
        self._delta: int | None = None
        self._estimate: Savings | None = None
        self._observation: BatchObservation | None = None
        self._failures: tuple[str, ...] = ()
        self._seen: tuple[bool, ...] = ()
        self._check: _Recheck | None = None
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setChecked(False)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.body = QWidget()
        self.source, self.counts, self.batch, self.space, self.reasons = (QLabel() for _ in range(5))
        for label in (self.source, self.counts, self.batch, self.space, self.reasons):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._build()
        self.set_actions(undo=False, rescan=False)
        self.retranslate()
        self.hide()

    def _build(self) -> None:
        self.records, self.undo, self.rescan, self.dismiss = (QPushButton() for _ in range(4))
        self.report = QPushButton()
        self.report.clicked.connect(lambda: self._request(self._show_report))
        self.records.clicked.connect(lambda: self._request(self.records_requested.emit))
        self.undo.clicked.connect(lambda: self._request(self.undo_requested.emit))
        self.rescan.clicked.connect(lambda: self._request(lambda: self.rescan_requested.emit(self._source)))
        self.dismiss.clicked.connect(self.clear)
        self.toggle.toggled.connect(self._expand)
        buttons = QGridLayout()
        for index, button in enumerate((self.records, self.undo, self.rescan, self.dismiss)):
            buttons.addWidget(button, index // 2, index % 2)
        content = QVBoxLayout(self.body)
        content.setContentsMargins(0, 0, 0, 0)
        for label in (self.source, self.counts, self.batch, self.space, self.reasons):
            content.addWidget(label)
        content.addLayout(buttons)
        content.addWidget(self.report)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidget(self.body)
        self.popup = _DetailsPopup(self)
        popup_layout = QVBoxLayout(self.popup)
        popup_layout.addWidget(self.scroll)
        self.popup.hidden.connect(lambda: self.toggle.setChecked(False))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.toggle)
        self._expand(False)

    def _expand(self, expanded: bool) -> None:
        self.body.setVisible(expanded)
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        if not expanded:
            self.popup.hide()
            return
        self.popup.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,
                                self.window().testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen))
        screen = self.screen().availableGeometry()
        self.popup.resize(min(_DETAIL_WIDTH, screen.width()), min(_DETAIL_HEIGHT, screen.height()))
        anchor = self.toggle.mapToGlobal(QPoint(0, self.toggle.height()))
        self.popup.move(max(screen.left(), min(anchor.x(), screen.right() - self.popup.width() + 1)),
                        max(screen.top(), min(anchor.y(), screen.bottom() - self.popup.height() + 1)))
        self.popup.show()

    def hideEvent(self, event: QHideEvent) -> None:
        """Close the transient details whenever the owning result page is hidden."""
        self.popup.hide()
        super().hideEvent(event)

    def _request(self, callback: Callable[[], None]) -> None:
        self.toggle.setChecked(False)
        callback()

    def show_summary(self, summary: MoveSummary, root: Node | None, baseline: CapacityLedger | None, *,
                     estimate: Savings | None = None, failed: Sequence[Node] = (),
                     observation: BatchObservation | None = None) -> None:
        """Capture scalar scope/measurement data only; a previous scan is the labeled baseline."""
        self._summary = summary
        self._estimate = estimate
        self._observation = observation
        self._failures = tuple(path for node in failed[:_MAX_FAILED_PATHS] if (path := node.path))
        self._reset_check()
        self._source = (root.path or "") if root is not None else ""
        self._identity = unpack_snapshot(root.snapshot).identity if root is not None and root.snapshot else None
        if self._identity is not None and not all(self._identity):
            self._identity = None
        self._before = baseline.free if baseline is not None else None
        self._before_at = baseline.measured_at if baseline is not None else 0.0
        self._after_at, self._delta = 0.0, None
        self.show()
        self.retranslate()

    def observe(self, root: Node, ledger: CapacityLedger | None) -> None:
        """Compare only later observations of the same recorded root, including unrelated activity."""
        if (self._summary is None or ledger is None
                or self._identity is None or root.snapshot is None or root.path != self._source
                or unpack_snapshot(root.snapshot).identity != self._identity
                or ledger.measured_at <= max(self._before_at, self._after_at)):
            return
        self._delta = ledger.free - self._before if self._before is not None and ledger.free is not None else None
        self._after_at = ledger.measured_at
        self._reset_check()
        if self._failures and ledger.coverage.complete:
            self._check = worker = _Recheck(root, self._failures, self)
            worker.checked.connect(self._observed)
            worker.finished.connect(self._check_finished)
            worker.finished.connect(worker.deleteLater)
            worker.start()
        self.retranslate()

    def _reset_check(self) -> None:
        if self._check is not None:
            self._check.requestInterruption()
            self._check = None
        self._seen = ()

    def _observed(self, seen: tuple[bool, ...]) -> None:
        if self.sender() is self._check:
            self._seen = seen

    def _check_finished(self) -> None:
        if self.sender() is self._check:
            self._check = None

    def report_text(self) -> str:
        """Separate the approved batch estimate, actual move outcomes and OS observations."""
        if self._summary is None:
            return ""
        lines = [self.source.text(), self.counts.text()]
        estimate = self._estimate
        maximum = estimate.recoverable_max if estimate is not None else None
        if self._observation is not None:
            lines.append(self.batch.text())
            data = self._observation
            if data.delta is not None and data.estimate is not None:
                lines.append(tr("group_difference", difference=format_change(data.delta - data.estimate, self.unit)))
        elif estimate is not None:
            upper = tr("size_unknown") if maximum is None else f"0–{format_size(maximum, self.unit)}"
            lines.append(tr("group_estimate", range=upper))
        if self._before is not None and self._delta is not None:
            lines.append(tr("group_before_after", before=format_size(self._before, self.unit),
                            after=format_size(self._before + self._delta, self.unit)))
            if self._observation is None and maximum is not None:
                lines.append(tr("group_difference", difference=format_change(self._delta - maximum, self.unit)))
        lines.extend((self.space.text(), self.space.toolTip(), self.reasons.text()))
        if self._failures:
            lines.append(tr("group_failed_paths", count=f"{len(self._failures)}/{self._summary.failed}"))
            for row, path in enumerate(self._failures):
                status = tr("size_unknown") if not self._seen else tr(
                    "group_observed" if self._seen[row] else "group_unobserved")
                lines.append(f"{status} · {path}")
        return "\n\n".join(lines)

    def _show_report(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("completion_title"))
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setTabChangesFocus(True)
        text.setAccessibleName(dialog.windowTitle())
        text.setPlainText(self.report_text())
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        fit_window(dialog, 660, 450)
        dialog.exec()
        dialog.deleteLater()

    def set_actions(self, *, undo: bool, rescan: bool) -> None:
        """Reflect the existing owner's guards; a button never extends undo authority."""
        self.undo.setEnabled(undo)
        self.rescan.setEnabled(rescan and bool(self._source))

    def clear(self) -> None:
        """Dismiss retained metadata without changing any operation or undo state."""
        self._summary = None
        self._reset_check()
        self._failures, self._estimate, self._observation = (), None, None
        self.batch.clear()
        self._source, self._identity, self._before = "", None, None
        self.set_actions(undo=False, rescan=False)
        self.hide()

    def retranslate(self) -> None:
        """Format retained counts, refusal reasons and separately observed free space."""
        self.toggle.setText(tr("completion_title"))
        self.toggle.setAccessibleDescription(tr("completion_title"))
        self.records.setText(tr("action_recent_actions"))
        self.undo.setText(tr("completion_undo"))
        self.report.setText(tr("group_report"))
        self.rescan.setText(tr("group_check_failures" if self._failures else "completion_rescan"))
        self.dismiss.setText(tr("completion_dismiss"))
        summary = self._summary
        if summary is None:
            return
        self.source.setText(tr("completion_source", path=self._source or tr("multi_roots")))
        self.counts.setText(tr("completion_counts", moved=format_count(summary.moved),
                               skipped=format_count(summary.skipped), failed=format_count(summary.failed),
                               size=format_size(summary.moved_bytes, self.unit)))
        self.toggle.setText(tr("completion_title") + " — " + self.counts.text())
        self.toggle.setToolTip(self.toggle.text())
        change = tr("size_unknown") if self._delta is None else (
            ("+" if self._delta >= 0 else "−") + format_size(abs(self._delta), self.unit))
        data = self._observation
        self.batch.setText(batch_space(data, summary.moved_bytes, self.unit) if data else "")
        self.batch.setVisible(data is not None)
        self.space.setText(tr("completion_space", change=change))
        self.space.setToolTip(tr("completion_measurements", before=format_time(self._before_at),
                                 after=format_time(self._after_at)) if self._delta is not None else
                              tr("completion_space_pending"))
        self.reasons.setText(self._reason_text(summary))

    def _reason_text(self, summary: MoveSummary) -> str:
        reasons = []
        for reason, count in summary.skip_reasons[:_MAX_REASONS]:
            key = f"trash_skip_{reason}"
            reasons.append(tr("completion_reason", reason=tr(key) if key in EN else reason,
                              count=format_count(count)))
        detail = "; ".join(reasons)
        if len(summary.skip_reasons) > _MAX_REASONS:
            detail += " " + tr("completion_more")
        if summary.journal_errors or summary.copy_errors:
            detail += " " + tr("completion_errors", journal=format_count(summary.journal_errors),
                               copies=format_count(summary.copy_errors))
        return (detail + "\n" if detail else "") + tr("completion_hint")
