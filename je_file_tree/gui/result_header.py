"""The line above the result pages: which folder, how large, what to do next, and where the space is.

It replaces the band of buttons under the tool bar. The folder's name and totals stay in sight on every
page, the actions stand at the right, and the space strip below marks the part the selection lies in.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QEvent
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QSizePolicy, QToolBar, QToolButton, QVBoxLayout, QWidget

from je_file_tree.core.node import Node
from je_file_tree.gui.elided_label import ElidedLabel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.locale_font import TITLE, emphasise
from je_file_tree.gui.result_overview import ResultOverview
from je_file_tree.gui.space_strip import SpaceStrip
from je_file_tree.gui.text_scale import text_scaled

_NAME_SHARE = .3  # of the line, for the folder's name before it is shortened
_SPACING = 12


class ResultHeader(QWidget):
    """The scan's name, totals and state, the quick actions, and the thin space strip."""

    def __init__(self, overview: ResultOverview, actions: QToolBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.overview, self.actions = overview, actions
        self.name = ElidedLabel()
        self.name.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.name.setMinimumWidth(0)
        emphasise(self.name, TITLE)
        self.strip = SpaceStrip()
        self._facts = QWidget()
        self._facts.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        facts = QHBoxLayout(self._facts)
        facts.setContentsMargins(0, 0, 0, 0)
        facts.setSpacing(_SPACING)
        facts.addWidget(self.name)
        facts.addWidget(overview, 1)
        self._tools = QWidget()  # the quick actions and, on wide windows, the pane switches
        tools = QHBoxLayout(self._tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(2)
        tools.addWidget(actions, 1)
        self._line = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._line.setSpacing(_SPACING)
        self._line.addWidget(self._facts, 1)
        self._line.addWidget(self._tools)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(self._line)
        layout.addWidget(self.strip)

    def show_scan(self, root: Node | None) -> None:
        """Name the scan and divide its space; every other figure is the overview's."""
        path = (root.path or "") if root is not None else ""
        name = tr("multi_roots") if root is not None and root.path is None else (
            os.path.basename(path.rstrip("\\/")) or path)
        if name != self.name.full_text():
            self.name.setText(name)
        self.name.setToolTip(path or name)
        self.strip.set_root(root)
        self.fit()

    def host_switches(self, switches: tuple[QToolButton, ...]) -> None:
        """Take the pane switches in at the right end (the narrow page chooser takes them back)."""
        for button in switches:
            self._tools.layout().addWidget(button)

    def show_figures(self, shown: bool) -> None:
        """Show the totals and the strip, or only the name and state on a page that opens with them."""
        self.overview.set_brief(not shown)
        self.strip.set_wanted(shown)

    def fit(self) -> None:
        """Give the name its share, the totals what is left, and the actions a line of their own if needed."""
        width = self.width()
        facts = self.overview.cards[0].sizeHint().width() + self.overview.state.sizeHint().width() + 3 * _SPACING
        name = min(self._name_width(), round(width * _NAME_SHARE))
        tools = self._tools.sizeHint().width()
        stacked = facts + name + tools > width
        self._line.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        room = width if stacked else width - tools - _SPACING
        self.name.setFixedWidth(max(name, 1))
        self.overview.fit_width(room - name - _SPACING)

    def _name_width(self) -> int:
        return self.name.fontMetrics().horizontalAdvance(self.name.full_text()) + text_scaled(4)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: divide the new width."""
        super().resizeEvent(event)
        self.fit()

    def event(self, event: QEvent) -> bool:
        """Qt: another set of actions, language or text size needs another division."""
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self.fit()
        return handled

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: measure the name again in its new font."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "_line"):
            self.fit()
