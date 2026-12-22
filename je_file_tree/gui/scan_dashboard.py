"""Post-scan summary rendered from already published results. No new filesystem work."""

from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QResizeEvent
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QToolBar, QToolButton,
    QVBoxLayout, QWidget,
)

from je_file_tree.core.formatting import format_change, format_count, format_share, format_size
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.result_highlights import ElidedButton
from je_file_tree.gui.insight_cards import InsightCards
from je_file_tree.gui.locale_font import emphasise
from je_file_tree.gui.overview_insights import InsightSources
from je_file_tree.gui.result_overview import ResultOverview
from je_file_tree.gui.space_strip import SpaceStrip
from je_file_tree.gui.text_scale import text_scaled

if TYPE_CHECKING:
    from je_file_tree.core.node import Node
    from je_file_tree.gui.main_window import MainWindow
    from je_file_tree.gui.results_view import ResultsView


_BAR = 6  # the height of the disk usage bar
_ROWS_WIDTH = 560  # unscaled page width from which the three largest folders stand side by side


def _strip_of(text: QLabel, button: QPushButton) -> QWidget:
    """A sentence with its button at the end of the line."""
    line = QWidget()
    row = QHBoxLayout(line)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(text, 1)
    row.addWidget(button)
    return line


def _label() -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return label


class ScanDashboard(QWidget):
    """The overview: how much space, made of what, then what can be done about it.

    Bounded snapshots, with explicit partial and unavailable states.
    """

    folder_requested = Signal(object)

    def __init__(self, results: ResultsView) -> None:
        super().__init__()
        self.results = results
        self.summary = ResultOverview(interactive=True)
        self.strip = SpaceStrip(tall=True)
        self.strip.entry_requested.connect(self.folder_requested)
        self.next_step = _label()  # the home page's three steps carry on here (UI plan #312)
        self.next_step.setProperty("role", "caption")
        self.review_step = QPushButton()
        self.review_step.setProperty("role", "primary")
        self.review_step.clicked.connect(lambda: self.results.open_target("cleanup"))
        self.steps = _strip_of(self.next_step, self.review_step)
        self.steps.hide()
        self.cards = InsightCards()
        self.disk = _label()
        self.disk.setProperty("role", "caption")
        self.usage = QProgressBar()
        self.usage.setRange(0, 100)
        self.usage.setTextVisible(False)
        self.usage.setMaximumHeight(_BAR)
        self.hint = _label()
        self.hint.setProperty("role", "notice")
        self.commands = QToolBar()
        self.commands.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.title = _label()
        self.title.setProperty("role", "caption")
        self.growth = _label()
        self.trends = _label()
        emphasise(self.trends)
        self.diagnostics = _label()
        self.folders = [ElidedButton() for _ in range(3)]
        self._assemble()

    def _assemble(self) -> None:
        """One surface for the space itself; the cards and the growth below stand on the page."""
        self.hero = QFrame()
        self.hero.setProperty("role", "card")
        column = QVBoxLayout(self.hero)
        column.setContentsMargins(6, 12, 6, 10)
        column.setSpacing(8)
        for widget in (self.summary, self.strip, self.title):
            column.addWidget(widget)
        self._rows = QGridLayout()
        self._rows.setHorizontalSpacing(8)
        self._rows.setVerticalSpacing(2)
        for index, button in enumerate(self.folders):
            button.clicked.connect(lambda _checked=False, row=index: self._locate(row))
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.setProperty("role", "list")
        column.addLayout(self._rows)
        column.addWidget(self.disk)
        column.addWidget(self.usage)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        for widget in (self.hint, self.hero, self.cards, self.steps, self.trends, self.growth, self.diagnostics,
                       self.commands):
            layout.addWidget(widget)
        layout.addStretch(1)
        self._columns = 0
        self._arrange()

    def _arrange(self) -> None:
        """The largest folders side by side while three fit, else one under another."""
        columns = len(self.folders) if self.width() >= text_scaled(_ROWS_WIDTH) else 1
        if columns == self._columns:
            return
        self._columns = columns
        for index, button in enumerate(self.folders):
            self._rows.addWidget(button, index // columns, index % columns)
        for column in range(len(self.folders)):
            self._rows.setColumnStretch(column, int(column < columns))

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: rearrange the largest folders for the new width."""
        super().resizeEvent(event)
        self._arrange()

    def _locate(self, index: int) -> None:
        outcome = self.results.outcome
        if outcome and outcome.top_folders and index < len(outcome.top_folders):
            folder = outcome.top_folders[index]
            if folder.parent is outcome.result.root:
                self.folder_requested.emit(folder)

    def _show_steps(self, root: Node | None) -> None:
        self.next_step.setText(tr("overview_next_step"))
        self.review_step.setText(tr("overview_review_step"))
        self.steps.setVisible(root is not None and bool(root.file_count))

    def render(self) -> None:
        """Read at most three folders and three changes from the existing worker-sorted lists."""
        view = self.results
        outcome = view.outcome
        root = outcome.result.root if outcome else None
        errors = len(outcome.result.errors) if outcome else 0
        state = ("partial" if errors or outcome.partial else "complete") if outcome else "live"
        unit = self.summary.unit = view.overview.unit
        self.summary.show_totals(root, state, errors)
        self.strip.unit = unit
        self.strip.set_root(root)
        self.strip.retranslate()
        self._show_steps(root)
        targets = ("tab_chart", "capacity_details", "tab_largest", "tab_contents")
        for button, target in zip(self.summary.values, targets, strict=True):
            button.setEnabled(outcome is not None and (target != "capacity_details" or outcome.capacity is not None))
            button.setToolTip(tr(target))
            button.setAccessibleDescription(f"{button.text()} · {tr(target)}")
        self.commands.setAccessibleName(tr("interface_overview"))
        self.commands.setVisible(outcome is not None)
        self._capacity(unit)
        hint = self._hint_text(errors)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self._show_folders(unit)
        self._growth(unit)
        self._details(unit)

    def _hint_text(self, errors: int) -> str:
        """What to know before reading the figures: unread folders, a running or an empty scan."""
        outcome = self.results.outcome
        if errors:
            return tr("interface_retry")
        if outcome is None:
            return tr("overview_live_hint")
        if outcome.partial:
            return tr("highlights_partial")
        return "" if outcome.result.root.file_count else tr("interface_empty")

    def _show_folders(self, unit: str) -> None:
        """The three largest folders of the scanned one: the strip's key, with the same colours."""
        outcome = self.results.outcome
        root = outcome.result.root if outcome else None
        self.title.setText(tr("highlights_folders_label"))
        folders = outcome.top_folders if outcome and outcome.top_folders else ()
        self.title.setVisible(any(f.parent is root for f in folders[:len(self.folders)]))
        for i, button in enumerate(self.folders):
            folder = folders[i] if i < len(folders) else None
            if folder is None or folder.parent is not root:
                button.hide()
                continue
            text = tr("highlights_folder", name=folder.name, size=format_size(folder.size, unit))
            if root.size > 0:
                text += f"   {format_share(folder.size / root.size)}"
            button.setText(text.replace("&", "&&"))
            button.setAccessibleName(text)
            button.setToolTip(f"<span>{escape(text)}</span>")
            button.show()
        self._paint_key()

    def _paint_key(self) -> None:
        """Mark each listed folder with the colour of its part of the strip."""
        outcome = self.results.outcome
        shown = [part.node for part in self.strip.parts]
        for button, folder in zip(self.folders, (outcome.top_folders or ()) if outcome else (), strict=False):
            button.setIcon(self.strip.swatch(shown.index(folder)) if folder in shown else QIcon())

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: another theme or accent colours the strip and its key anew."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_rows"):
            self._paint_key()

    def _details(self, unit: str) -> None:
        view = self.results
        self.cards.show_insights(self.sources(), unit)
        detail = view.reader_notice.text() if not view.reader_notice.isHidden() else ""
        self.diagnostics.setVisible(view.navigation.profile.mode == "advanced" and bool(detail))
        self.diagnostics.setText(detail)

    def sources(self) -> InsightSources:
        """Copy what the eight overview cards need from results already on screen."""
        view = self.results
        outcome = view.outcome
        if outcome is None:
            return InsightSources()
        ledger = outcome.capacity
        duplicates = view.duplicates.verified_groups
        queue = getattr(getattr(self.window(), "review_queue", None), "queue", None)
        return InsightSources(
            root=outcome.result.root,
            disk_used=ledger.used if ledger is not None else None,
            disk_total=ledger.total if ledger is not None else None,
            cleanable=view.cleanup.proposal_summary, cleanup_running=view.cleanup.busy,
            duplicate_groups=len(duplicates) if duplicates is not None else None,
            duplicate_extra=sum(group.extra for group in duplicates or ()),
            categories=outcome.categories, largest=outcome.largest, ages=outcome.ages,
            errors=len(outcome.result.errors), partial=outcome.partial, temp_folders=len(outcome.temp),
            review=len(queue) if queue is not None else 0)

    def _growth(self, unit: str) -> None:
        panel = self.results.changes
        self.trends.setText(tr("interface_growth"))
        if panel.busy:
            label = tr("changes_running")
        elif panel.saved is None or self.results.outcome is None:
            label = tr("interface_compare")
        else:
            root_name = self.results.outcome.result.root.name or tr("multi_roots")
            rows = [f"{format_change(row.change, unit)}   {row.path or root_name}" for row in panel.changes[:3]
                    if row.change > 0]
            label = "\n".join(rows) or tr("interface_no_growth")
        self.growth.setText(label)

    def _capacity(self, unit: str) -> None:
        outcome = self.results.outcome
        ledger = outcome.capacity if outcome else None
        if ledger is None or not ledger.total or ledger.used is None or not 0 <= ledger.used <= ledger.total:
            self.usage.hide()
            self.disk.setText(tr("interface_unknown") if outcome else "")
            return
        text = tr("interface_capacity", used=format_size(ledger.used, unit), total=format_size(ledger.total, unit))
        self.disk.setText(text)
        self.usage.setValue(round(100 * ledger.used / ledger.total))
        self.usage.setAccessibleName(text)
        self.usage.show()


class AnalysisStatus(QToolButton):
    """Show a compact count without overriding selection messages or progress controls."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.owner = window
        self.clicked.connect(window._actions["tasks"].trigger)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event) -> None:
        """Sample only for the visible workspace tab."""
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event) -> None:
        """Stop sampling inactive tabs."""
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        """Count the source scan and visible or queued analyses, without probing any worker."""
        owner = self.owner
        results = owner.results
        count = sum((owner._worker is not None, results.cleanup.busy, results.duplicates.running,
                     results.changes.busy, results.search.busy, results.users.busy, results.programs.busy,
                     results.ai.busy, results.git.busy))
        for dialog in owner._path_dialogs:
            worker = getattr(dialog, "worker", None)
            if worker is not None and hasattr(worker, "isRunning") and worker.isRunning():
                count += 1
        text = tr("interface_jobs", count=format_count(count))
        hint = tr("interface_jobs_tip", tasks=format_count(count), pending=format_count(owner._follow.pending_count))
        self.setText(text)
        self.setToolTip(hint)
        self.setAccessibleName(hint)
