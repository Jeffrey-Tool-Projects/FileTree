"""What the results page says about a scan: totals, notices, chart controls and legend."""

from __future__ import annotations

import html

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QFont, QFontMetrics

from je_file_tree.core.advice import Adviser
from je_file_tree.core.analysis import AGES, CATEGORIES
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.gui.node_text import node_path
from je_file_tree.gui import elevation
from je_file_tree.gui.age_colours import AGE_COLOURS, UNKNOWN_AGE_COLOUR
from je_file_tree.gui.change_colours import CHANGE_COLOURS, SAME
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS
from je_file_tree.gui.charts import SUNBURST, TREE, TREEMAP
from je_file_tree.gui.folder_contents import is_folder
from je_file_tree.gui.last_results import notice_text
from je_file_tree.gui.i18n import format_duration, tr
from je_file_tree.gui.tree_model import NODE_ROLE
from je_file_tree.gui.treemap_widget import BY_AGE, BY_CHANGE, BY_FOLDER, BY_SIZE, SIZE_BANDS
from je_file_tree.gui.results_parts import (
    _HIGHLIGHT_FILES, _SLOW_REASONS, AI_TAB, CHANGES_TAB, CHART_TAB, CLEANUP_TAB, CONTENTS_TAB, DASHBOARD_TAB,
    DUPLICATES_PAGE, GIT_TAB, HISTORY_TAB, LARGEST_TAB, MEDIA_TAB, PROBLEMS_TAB, PROGRAMS_TAB, REVIEW_TAB,
    SUGGESTIONS_PAGE, TASKS_TAB, USERS_TAB,
)


class ResultsSummary:
    """Part of ``ResultsView``: what the results page says about a scan: totals, notices, chart controls and legend."""

    def _update_overview(self) -> None:
        self._update_metrics()
        self._render_dashboard()
        outcome = self._outcome
        root = outcome.result.root if outcome is not None else self.tree_model.root
        if outcome is not None:
            state = "partial" if outcome.partial or outcome.result.errors else "complete"
        else:
            state = "live" if self.scan_bar.isVisibleTo(self) else "empty"
        self.overview.show_totals(root, state, len(outcome.result.errors) if outcome else 0)
        self.header.show_scan(root)
        folders = outcome.top_folders if outcome is not None else None
        if root is not None and folders is not None:
            folders = tuple(node for node in folders if node.parent is root)
        coverage = outcome.capacity.coverage if outcome is not None and outcome.capacity is not None else None
        self.highlights.show_scan(folders, state, coverage)
        files = tuple(outcome.largest[:_HIGHLIGHT_FILES]) if outcome is not None else ()
        self.highlights.show_files(files, self._adviser)
        self._analysis_hint.setText(tr("overview_live_hint" if outcome is None else "overview_result_hint"))

    def _analysis_page_changed(self) -> None:
        # Keep a page chosen during the scan, including a return to Contents.
        self._initial_page_pending = False
        self._render_dashboard()

    def _render_dashboard(self) -> None:
        if self.tabs.currentIndex() == DASHBOARD_TAB:
            self.dashboard.render()

    def _open_metric(self, key: str) -> None:
        if self._outcome is None:
            return
        if key == "allocated":
            self.capacity.details.click()
        elif key == "folders":
            self._dashboard_folder(self._outcome.result.root)
        elif key == "size":
            self.tabs.setCurrentIndex(CHART_TAB)
        elif key == "files":
            self.show_all_largest()
            self.tabs.setCurrentIndex(LARGEST_TAB)

    def _strip_entry(self, node: Node) -> None:
        """A part of the space strip opens its entry where the page can show it, else in the folder's list."""
        if self.tabs.currentIndex() == CHART_TAB:
            self.charts.set_view_root(node if is_folder(node) else node.parent)
        else:
            self.tabs.setCurrentIndex(CONTENTS_TAB)
        self.select_node(node)

    def _dashboard_folder(self, folder: Node) -> None:
        self.tabs.setCurrentIndex(CONTENTS_TAB)
        self.select_node(folder)

    def _update_metrics(self) -> None:
        """Keep logical proposals and duplicates distinct from volume capacity."""
        outcome = self._outcome
        # The text line repeated the overview's numbers (and called problems "issues"): it stays hidden, its
        # text kept for reading aloud and exports only (UI plan #307).
        self.metrics.hide()
        if outcome is None:
            return
        capacity = outcome.capacity
        proposals = self.cleanup.display_summary

        def amount(value: int | None) -> str:
            return format_size(value, self._unit) if value is not None else "—"

        self.metrics.setText(tr("clean_metrics", used=amount(capacity.used if capacity else None),
                                free=amount(capacity.free if capacity else None),
                                cleanup=amount(proposals[1] if proposals else None),
                                copies=amount(self.duplicates.extra_bytes),
                                errors=format_count(len(outcome.result.errors))))

    def _refresh_advice(self) -> None:
        """Answer *can it go?* again once the clean-up suggestions of the scan on screen changed.

        Building the adviser reads the suggested entries only (no tree walk); an unchanged result is
        skipped, since the panel also announces unit and language changes.
        """
        groups = self.cleanup.groups if self.cleanup.proposal_summary is not None else None
        if groups is self._advice_groups and self._adviser.ready == (groups is not None):
            return
        self._advice_groups = groups
        self._adviser = Adviser(self._places, groups)
        for model in (self.largest_model, self.search_model):
            model.set_adviser(self._adviser)
        self.tree_model.set_adviser(self._adviser)
        self.details.set_adviser(self._adviser)
        self._update_overview()

    def _show_cleanup_highlight(self) -> None:
        self._open_cleanup_page(SUGGESTIONS_PAGE)

    def _open_cleanup_page(self, page: int) -> None:
        self.tabs.setCurrentIndex(CLEANUP_TAB)
        self.cleanup_pages.setCurrentIndex(page)

    def _tree_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        node = current.data(NODE_ROLE) if current.isValid() else None
        self._open_for(node if isinstance(node, Node) else None)
        self.charts.set_selected(node)
        self.selection_changed.emit(node)
        if self._scope_button.isChecked():
            self._scope_timer.start()  # moving through the tree with the arrow keys recomputes once, at the end

    def _choose_chart(self, mode: str) -> None:
        self.set_chart_mode(mode)
        self.chart_setting_changed.emit("chart_mode", mode)

    def _choose_levels(self) -> None:
        levels = self._levels_combo.currentData()
        if levels is not None and levels != self.charts.treemap.levels:
            self.charts.treemap.set_levels(int(levels))
            self.chart_setting_changed.emit("treemap_levels", int(levels))

    def _choose_colours(self) -> None:
        mode = self._colours_combo.currentData()
        if mode is not None and mode != self.charts.treemap.colour_mode:
            self.charts.set_colour_mode(str(mode))
            self.chart_setting_changed.emit("treemap_colours", str(mode))
            self._update_chart_controls()
            self._update_texts()

    def _choose_tree_orientation(self) -> None:
        orientation = self._tree_orientation_combo.currentData()
        if orientation is not None and orientation != self.charts.tree.orientation:
            self.charts.tree.set_orientation(str(orientation))
            self.chart_setting_changed.emit("tree_orientation", str(orientation))

    def _update_chart_controls(self) -> None:
        """Show shared colour choices for treemap/sunburst, and the matching legend."""
        treemap_on_screen = self.charts.mode == TREEMAP
        self._treemap_options.setVisible(self.charts.mode in (TREEMAP, SUNBURST))
        self._levels_label.setVisible(treemap_on_screen)
        self._levels_combo.setVisible(treemap_on_screen)
        self._tree_options.setVisible(self.charts.mode == TREE)
        by_folder = self.charts.mode == TREE or (self.charts.mode in (TREEMAP, SUNBURST)
                                                  and self.charts.treemap.colour_mode == BY_FOLDER)
        self._legend.setVisible(not by_folder)
        self._show_legend()

    def _show_comparison(self) -> None:
        self._comparison_request_tab = self.tabs.currentIndex()
        if self._comparison_request_tab != CHANGES_TAB:
            self._before_changes = self._comparison_request_tab
        self.tabs.setTabVisible(CHANGES_TAB, True)
        self.navigation.refresh()
        self.tabs.setCurrentIndex(CHANGES_TAB)

    def _return_from_changes(self, tab: int) -> None:
        if self.tabs.currentIndex() == CHANGES_TAB and self.tabs.isTabVisible(tab):
            self.tabs.setCurrentIndex(tab)

    def _compare_failed(self, reason: str) -> None:
        if self.changes.saved is None:
            self._changes_shown(False)
        else:
            self._return_from_changes(self._comparison_request_tab)
            self._render_dashboard()
        self.compare_failed.emit(reason)

    def _changes_shown(self, shown: bool) -> None:
        self._render_dashboard()
        self.charts.set_changes(self.changes.changes)
        self._show_legend()
        if not shown:
            self._return_from_changes(self._before_changes)
        self.tabs.setTabVisible(CHANGES_TAB, shown)
        self.navigation.refresh()

    def _treemap_clicked(self, node: Node) -> None:
        self.select_node(node)

    def _treemap_root_changed(self, node: Node | None) -> None:
        self.breadcrumbs.visit(node)
        self._treemap_up.setEnabled(node is not None and node.parent is not None)

    def _update_texts(self) -> None:
        self._update_scope_button()
        errors = len(self._outcome.result.errors) if self._outcome else 0
        titles = ("tab_contents", "tab_chart", "tab_largest", "tab_search", "tab_cleanup", "tab_types", "tab_age",
                  "tab_changes")
        for position, key in enumerate(titles):
            self.tabs.setTabText(position, tr(key))
        self.cleanup_pages.setTabText(SUGGESTIONS_PAGE, tr("cleanup_suggestions"))
        self.cleanup_pages.setTabText(DUPLICATES_PAGE, tr("tab_duplicates"))
        self.tabs.setTabText(PROBLEMS_TAB, tr("tab_problems_count", count=errors) if errors else tr("tab_problems"))
        self.tabs.setTabText(USERS_TAB, tr("tab_users"))
        self.tabs.setTabText(PROGRAMS_TAB, tr("tab_programs"))
        self.tabs.setTabText(AI_TAB, tr("tab_ai"))
        self.tabs.setTabText(GIT_TAB, tr("tab_git"))
        self.tabs.setTabText(DASHBOARD_TAB, tr("interface_overview"))
        self.tabs.setTabText(TASKS_TAB, tr("action_tasks").rstrip("….").rstrip("…"))
        self.tabs.setTabText(HISTORY_TAB, tr("action_history").rstrip("….").rstrip("…"))
        self.tabs.setTabText(MEDIA_TAB, tr("action_media_distribution").rstrip("….").rstrip("…"))
        self.tabs.setTabText(REVIEW_TAB, tr("nav_review"))
        if (review := self.review_view()) is not None:
            review.retranslate()
        self._media_intro.setText(tr("media_page_waiting"))
        self.media_open.setText(tr("media_page_open"))
        self.navigation.refresh()
        self._focus_label.setText(tr("largest_focus", what=self._focus_text()) if self._focus else "")
        self._problems_bar.setVisible(bool(errors) and elevation.can_elevate())
        self._show_legend()
        self.summary.setText(self._summary_text())
        self._update_reader_notice()
        older = self._outcome is not None and not self._outcome.current
        for label, wanted in ((self.older_notice, older), (self.saved_notice, not older)):
            label.setText(notice_text(self._outcome) if wanted else "")
            label.setVisible(bool(label.text()))
        self._update_overview()
        for hint in self._empty_hints:
            hint.refresh()
        for cards in (self.problems_cards, self.largest_cards, self.types_cards):  # ages always list five rows
            cards.refresh_hint()

    def _update_reader_notice(self) -> None:
        """Say when a scan read its folders in Python although a faster reader exists, and why.

        The reason is recorded by the scan (``ScanResult.slow_reason``): nothing is asked of the disk here.
        """
        result = self._outcome.result if self._outcome is not None else None
        reason = result.slow_reason if result is not None else ""
        if reason not in _SLOW_REASONS or result is None:
            self.reader_notice.hide()
            return
        why = tr(f"reader_slow_{reason}", detail=result.slow_detail)
        self.reader_notice.setText(tr("reader_slow", why=why))
        self.reader_notice.setToolTip(result.slow_detail)
        self.reader_notice.show()

    def _summary_text(self) -> str:
        outcome = self._outcome
        root = outcome.result.root if outcome is not None else self.tree_model.root
        if root is None:
            return ""
        self.summary.setToolTip(node_path(root))
        values = {"path": html.escape(self._fitting_path(node_path(root))),
                  "size": format_size(root.size, self._unit),
                  "allocated": format_size(root.allocated, self._unit), "files": format_count(root.file_count),
                  "folders": format_count(root.dir_count)}
        if outcome is None:
            return tr("summary_live", **values)
        key = "summary_partial" if outcome.partial else "summary"
        text = tr(key, time=format_duration(outcome.result.elapsed), **values)
        if root.path is None:
            text += "<br>" + html.escape(tr("multi_hint"))
        if outcome.result.hard_links is not None:
            info = outcome.result.hard_links
            text += "<br>" + tr("hard_links_summary", size=format_size(root.accounted_size, self._unit),
                                allocated=format_size(root.accounted_allocated, self._unit),
                                aliases=format_count(info.aliases),
                                unknown=format_count(info.unknown))
        return text

    def _fitting_path(self, path: str) -> str:
        """``path`` shortened in the middle to half the summary line's width (it is shown in bold)."""
        font = QFont(self.summary.font())
        font.setBold(True)
        room = max(self.summary.width() // 2, 160)
        return QFontMetrics(font).elidedText(path, Qt.TextElideMode.ElideMiddle, room)

    def _show_legend(self) -> None:
        """The chart's legend; by age its entries open the largest files of that age (UI plan #309)."""
        self._legend.set_items(self._legend_items())
        by_age = self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_AGE
        self._legend.set_keys([*AGES, ""] if by_age else ())

    def _legend_items(self) -> list[tuple[str, str]]:
        if self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_AGE:
            self._legend.setToolTip(tr("age_colour_tip"))
            return ([(AGE_COLOURS[age], tr(f"age_{age}")) for age in AGES]
                    + [(UNKNOWN_AGE_COLOUR, tr("age_colour_unknown"))])
        if self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_SIZE:
            self._legend.setToolTip(tr("size_colour_tip"))
            labels = []
            low = 0
            for limit, colour in SIZE_BANDS:
                text = (tr("size_band_below", size=format_size(limit, self._unit)) if low == 0 else
                        tr("size_band_above", size=format_size(low, self._unit)) if limit is None else
                        f"{format_size(low, self._unit)} – {format_size(limit, self._unit)}")
                labels.append((colour, text))
                low = limit or low
            return labels
        if self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_CHANGE:
            tip = tr("change_colour_tip")
            if self.changes.breakdown:
                tip += "\n" + tr("saved_breakdown_hint")
            self._legend.setToolTip(tip)
            if self.changes.saved is None:
                return [(CHANGE_COLOURS[SAME], tr("change_colour_none"))]
            limited = self.changes.incomplete or self.changes.depth is not None
            return [(colour, tr("change_colour_unconfirmed" if limited and kind == SAME else f"change_colour_{kind}"))
                    for kind, colour in CHANGE_COLOURS.items()]
        self._legend.setToolTip("")
        sizes = {stat.category: stat.size for stat in self._categories}
        parts = []
        for category in CATEGORIES:
            size = sizes.get(category)
            if size is None:
                continue
            colour = CATEGORY_COLOURS[category]
            label = f"{tr(f'category_{category}')} ({format_size(size, self._unit)})"
            parts.append((colour, label))
        return parts
