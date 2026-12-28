"""The panes of the results page: widths, narrow windows and the pages other parts add."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

from je_file_tree.gui.layout_profiles import PAGES as _TAB_ICONS
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import MoreRows, NAME, SIZE
from je_file_tree.gui.worker_lifecycle import retire_widget
from je_file_tree.gui.results_parts import (
    _ANALYSIS_MINIMUM, _COMPACT_NAVIGATION_WIDTH, _INFO_PANE_MINIMUM, _PANE_SHARES, _pane_sizes, _SETTLE_PASSES,
    _TREE_PANE_MINIMUM, _TREE_PANE_SLACK, CHART_TAB, CLEANUP_TAB, CONTENTS_TAB, DASHBOARD_TAB, HISTORY_TAB,
    SUGGESTIONS_PAGE,
)


class ResultsPanes:
    """Part of ``ResultsView``: the panes of the results page: widths, narrow windows and the pages other parts add."""

    def splitter_state(self) -> QByteArray:
        """The layout to save: the sizes the visible panes are shown at, so its shares are the ones seen.

        A ``QSplitter`` state holds the sizes last asked for, which the layout may have narrowed; a hidden
        pane keeps the size it will come back with.
        """
        if self._splitter_initialized:
            asked = _pane_sizes(self.splitter.saveState())
            shown = self.splitter.sizes()
            if len(asked) == len(shown):
                self.splitter.setSizes([asked[pane] if self.splitter.widget(pane).isHidden() else size
                                        for pane, size in enumerate(shown)])
        return self.splitter.saveState()

    def restore_splitter(self, state: QByteArray) -> bool:
        """Restore a valid saved layout without first-display defaults replacing it; keep every pane available.

        A layout saved with another number of panes (the two-pane page before the file-manager layout)
        is refused, so the first display divides the page afresh.
        """
        sizes = _pane_sizes(state)
        restored = len(sizes) == len(_PANE_SHARES) and self.splitter.restoreState(state)
        sizes = tuple(max(size, 0) for size in sizes)
        if restored and sum(sizes) > 0:
            # Kept as shares and applied at the first display: restored as pixels, a window narrower than
            # the one that saved them (another screen, a clamped geometry) took the whole difference from
            # the stretching middle pane, and the tree's share grew.
            self._restored_shares = tuple(size / sum(sizes) for size in sizes)
        self.splitter.setChildrenCollapsible(False)
        return restored

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Track the available viewport, even while the results page overflows it."""
        if (event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
                and self._history_click(watched, event.button())):
            return True
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self._responsive_layout()
        if watched is self.tree.viewport() and event.type() == QEvent.Type.Resize:
            self._fit_tree_name()
        if (watched is self.tree and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            current = self.tree.currentIndex()
            if current.isValid() and isinstance(current.internalPointer(), MoreRows):
                self._show_more_rows(current)
                return True
        return super().eventFilter(watched, event)

    def _fit_tree_name(self) -> None:
        """Let the tree's name column fill the pane up to the size, so no column is cut in half.

        Only while the column still has a width given here: one the user dragged is left alone. The other
        columns follow after the size, as the header's menu offers them.
        """
        header = self.tree.header()
        if not self.tree.isVisible() or header.sectionSize(NAME) not in (self._tree_name_width, text_scaled(250)):
            return
        room = self.tree.viewport().width() - (0 if header.isSectionHidden(SIZE) else header.sectionSize(SIZE))
        self._tree_name_width = max(text_scaled(110), room)
        header.resizeSection(NAME, self._tree_name_width)

    def _history_click(self, watched: QObject, button: Qt.MouseButton) -> bool:
        if button not in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
            return False
        if self.tabs.currentIndex() == CONTENTS_TAB:
            history, target = self.contents.breadcrumbs, self.contents.active.viewport()
        elif self.tabs.currentIndex() == CHART_TAB:
            history, target = self.breadcrumbs, self.charts.current_chart()
        else:
            return False
        if watched is not self.tree.viewport() and watched is not target:
            return False
        history.step(-1 if button == Qt.MouseButton.BackButton else 1)
        return True

    def _pane_key(self, button: QToolButton) -> str:
        return "panes/tree" if button is self.navigation.tree else "panes/details"

    def _choose_pane(self, button: QToolButton, checked: bool | None) -> None:
        if checked is None:
            self._pane_choices.pop(button, None)
            if self._navigation_settings is not None:
                self._navigation_settings.remove(self._pane_key(button))
        else:
            self._pane_choices[button] = checked
            if self._navigation_settings is not None:
                self._navigation_settings.setValue(self._pane_key(button), "show" if checked else "hide")
        self._responsive_layout()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: another theme draws the clean-up icon in its own text colour."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "smart_cleanup"):
            self.smart_cleanup.setIcon(palette_icon("cleanup", self.palette()))

    def _palette_changed(self, _name: str) -> None:
        self.charts.invalidate()
        self._show_legend()

    def _responsive_layout(self) -> None:
        """Reserve space for the open view, folding details first unless the user chose otherwise."""
        viewport = self.parentWidget()
        width = viewport.width() if viewport is not None else self.width()
        compact = width < text_scaled(_COMPACT_NAVIGATION_WIDTH)
        if compact != self.navigation.compact:
            direction = QHBoxLayout.Direction
            self._panes.setDirection(direction.TopToBottom if compact else direction.LeftToRight)
            self.navigation.set_compact(compact)
            if compact:
                self.navigation.take_switches()
            else:
                self.header.host_switches((self.navigation.tree, self.navigation.details))
        margins = self.layout().contentsMargins()
        room = width - margins.left() - margins.right()
        if not compact:
            room -= self.navigation.width() + self._panes.spacing()
        tree, details = self.navigation.tree, self.navigation.details
        handle = self.splitter.handleWidth()
        info_width = min(text_scaled(_INFO_PANE_MINIMUM), max(0, room // 2))
        self.info_pane.setMinimumWidth(info_width)
        if self._pane_choices.get(details):
            room -= info_width + handle
        reserved = self._left.minimumSizeHint().width() + handle if self._pane_choices.get(tree) else 0
        minimum = text_scaled(_ANALYSIS_MINIMUM)
        self._analysis.setMinimumWidth(max(0, min(room - reserved, minimum)))
        self._analysis.setMinimumHeight(self.changes.minimum_viewport_height()
                                        if self.tabs.currentWidget() is self.changes else 0)
        room -= max(minimum, self._analysis.widget().minimumSizeHint().width())
        tree_width = text_scaled(_TREE_PANE_MINIMUM) + handle
        dashboard = self.tabs.currentIndex() == DASHBOARD_TAB
        self.header.show_figures(not dashboard)  # the overview opens with the same figures and strip, large
        tree.setChecked(self._pane_choices.get(tree, room >= tree_width and not (dashboard and compact)))
        if tree.isChecked():
            room -= tree_width
        # The details pane repeats the scan's totals: shown by default beside the folder views only, so the
        # other pages get the width (UI plan #307). A pane the user opened or closed keeps that choice.
        folder_view = self.tabs.currentIndex() in (CONTENTS_TAB, CHART_TAB)
        details.setChecked(self._pane_choices.get(details, folder_view and room >= info_width + handle))

    def host_tasks(self, center: QWidget) -> None:
        """Show the window's task center as the task page of this workspace."""
        self.tasks_page.layout().addWidget(center)

    def host_history(self, dialog: QWidget) -> None:
        """Show ``dialog`` (a HistoryDialog made a widget) as the history page, replacing an older one."""
        self.clear_history()
        self.history_page.layout().addWidget(dialog)
        self.tabs.setCurrentWidget(self.history_page)

    def history_view(self) -> QWidget | None:
        """The history shown on the history page, if any."""
        layout = self.history_page.layout()
        return layout.itemAt(0).widget() if layout.count() else None

    def clear_history(self, *, wait: bool = True) -> None:
        """Stop and remove the hosted history (a new scan or closing the window).

        Without ``wait`` its canceled reader may still be busy; the hidden view then stays until that has ended.
        """
        view = self.history_view()
        if view is not None:
            view.shutdown(wait=wait)
            self.history_page.layout().removeWidget(view)
            view.hide()
            retire_widget(view, self)

    def _history_shown(self, index: int) -> None:
        if index == HISTORY_TAB and self.history_view() is None:
            self.tool_requested.emit("history")  # the window builds it for the selected folder
        # The media page holds scans and file operations while open, so only its own button opens it: passing
        # through the page from the navigation no longer locked scanning (UI review, U-20261219-09).

    def host_review(self, page: QWidget) -> None:
        """Show the window's review queue page (``gui/review_page.ReviewPage``) as a page of this workspace."""
        self.review_page.layout().addWidget(page)

    def review_view(self) -> QWidget | None:
        """The hosted review queue page, if any."""
        layout = self.review_page.layout()
        return layout.itemAt(0).widget() if layout.count() else None

    def host_media(self, dialog: QWidget) -> None:
        """Show ``dialog`` (a MediaDialog made a widget) as the media page; the window releases it on close."""
        self.media_waiting.hide()
        self.media_page.layout().addWidget(dialog)
        self.tabs.setCurrentWidget(self.media_page)

    def media_view(self) -> QWidget | None:
        """The media survey shown on the media page, if any."""
        layout = self.media_page.layout()
        return next((layout.itemAt(i).widget() for i in range(layout.count())
                     if layout.itemAt(i).widget() is not self.media_waiting), None)

    def release_media(self, dialog: QWidget) -> None:
        """Remove a closed media survey from its page (the window has already stopped it)."""
        self.media_page.layout().removeWidget(dialog)
        dialog.hide()
        self.media_waiting.show()

    def open_target(self, key: str) -> None:
        """Open a result page by key, the duplicate sub-page, or ask the window to open a tool."""
        if key in _TAB_ICONS:
            self.tabs.setCurrentIndex(_TAB_ICONS.index(key))
            if key == "media" and self.media_view() is None:
                self.tool_requested.emit("media")  # asked for by name (an overview card): open it in one click
            elif key == "cleanup":
                self.cleanup_pages.setCurrentIndex(SUGGESTIONS_PAGE)
        elif key == "duplicates":
            self.tabs.setCurrentIndex(CLEANUP_TAB)
            self.cleanup_pages.setCurrentWidget(self.duplicates)
        else:
            self.tool_requested.emit(key)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Qt: fit the scanned path in the summary line again."""
        super().resizeEvent(event)
        self.summary.setText(self._summary_text())
        if hasattr(self, "navigation"):
            self._responsive_layout()

    def showEvent(self, event: QShowEvent) -> None:
        """Qt: allocate the first split using the actual available width; later user adjustments persist."""
        super().showEvent(event)
        if self.parentWidget() is not None:
            self.parentWidget().installEventFilter(self)
        self._responsive_layout()
        QTimer.singleShot(0, self._initialize_splitter)

    def _initialize_splitter(self) -> None:
        if self._splitter_initialized or not self.isVisible():
            return
        if self._restored_shares is not None and self._apply_shares(_SETTLE_PASSES, None):
            return
        self._splitter_initialized = True
        width = self.splitter.width()
        # The tree keeps its names and sizes readable; the open folder's tiles take what is left.
        readable = self.tree.columnWidth(0) + self.tree.columnWidth(SIZE) + text_scaled(_TREE_PANE_SLACK)
        left = max(round(width * _PANE_SHARES[0]), min(readable, width * 2 // 5))
        right = round(width * _PANE_SHARES[2])
        self.splitter.setSizes([left, max(width - left - right, 0), right])

    def _apply_shares(self, passes: int, width: int | None) -> bool:
        """Divide the panes as the saved layout did, again each pass until the page's width settles.

        The first display can still change the width once or twice; applied once, the middle pane alone
        took that change. False when no visible pane has a saved share.
        """
        if self._splitter_initialized or not self.isVisible():
            return True
        shown = [share if not self.splitter.widget(pane).isHidden() else 0.0
                 for pane, share in enumerate(self._restored_shares or ())]
        if sum(shown) <= 0:  # a hidden pane keeps no width; the others share it as they did
            return False
        space = sum(self.splitter.sizes()) or self.splitter.width()  # the panes' own width, without handles
        self.splitter.setSizes([round(space * share / sum(shown)) for share in shown])
        if passes <= 0 or self.splitter.width() == width:
            self._splitter_initialized = True
        else:
            current = self.splitter.width()
            QTimer.singleShot(0, lambda: self._apply_shares(passes - 1, current))
        return True
