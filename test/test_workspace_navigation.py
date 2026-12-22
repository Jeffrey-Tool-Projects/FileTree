"""Page Back/Forward, tool entries in the navigation and the eight overview cards."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QItemSelectionModel

from test_change_watch_gui import _source
from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core.analysis import AgeStat, CategoryStat
from je_file_tree.core.node import Node
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.layout_profiles import LAUNCHERS, PAGES
from je_file_tree.gui.overview_insights import CARDS, LARGE_FILE, TARGETS, InsightSources, insights
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.page_history import PageHistory
from je_file_tree.gui.results_view import CLEANUP_TAB, DASHBOARD_TAB


def test_history_drops_forward_pages_on_a_new_visit_and_skips_missing_ones():
    history = PageHistory(limit=3)
    for key in ("home", "folder", "chart", "folder"):
        history.visit(key)
    assert history.current == "folder" and history.can_back and not history.can_forward
    assert history.step(-1) == "chart" and history.step(-1, available={"chart"}) is None
    assert history.current == "chart", "the oldest page fell out of the three-page limit"
    history.visit("search")
    assert not history.can_forward and history.step(1) is None
    history.prune({"folder", "search"})
    assert history.current == "search" and history.step(-1) == "folder"
    with pytest.raises(ValueError):
        PageHistory(limit=0)


def test_cards_report_unknown_values_instead_of_zero_and_name_their_targets():
    empty = insights(InsightSources(), "B", tr)
    assert [card.key for card in empty] == list(CARDS)
    assert all(card.target == TARGETS[card.key] for card in empty)
    assert {card.key for card in empty if not card.known} >= {"capacity", "cleanable", "duplicates", "media"}
    root = Node("owned-root", True, size=5 << 30, file_count=3, children=[])
    big = Node("big.iso", False, size=LARGE_FILE, parent=root)
    small = Node("small.txt", False, size=10, parent=root)
    cards = {card.key: card for card in insights(InsightSources(
        root=root, disk_used=50, disk_total=200, cleanable=(4, 2048), duplicate_groups=2, duplicate_extra=4096,
        categories=[CategoryStat("images", 300, 3), CategoryStat("video", 700, 1), CategoryStat("documents", 9, 9)],
        largest=[big, small], ages=[AgeStat("month", 1024, 6)], errors=2, partial=True, review=7), "B", tr)}
    assert cards["capacity"].value == "5,368,709,120 B" and "25.0 %" in cards["capacity"].detail
    assert cards["cleanable"].value == "2,048 B" and "4" in cards["cleanable"].detail
    assert cards["duplicates"].value == "4,096 B" and "2" in cards["duplicates"].detail
    assert cards["media"].value == "1,000 B" and "4" in cards["media"].detail
    assert cards["large"].value == "1" and cards["recent"].value == "1,024 B"
    assert cards["anomalies"].value == "2" and cards["anomalies"].detail == tr("insight_partial")
    assert cards["review"].value == "7"
    running = insights(InsightSources(root=root, cleanup_running=True), "B", tr)
    assert next(card for card in running if card.key == "cleanable").detail == tr("insight_running")


def test_navigation_lists_tools_and_steps_back_and_forward_between_pages(window, qapp, tmp_path):
    _source(window, tmp_path)
    results = window.results
    nav = results.navigation
    requested = []
    results.tool_requested.disconnect(window._open_tool)  # tool windows are not opened here
    results.tool_requested.connect(requested.append)
    labels = [nav.list.item(row).text() for row in range(nav.list.count())]
    assert len(labels) == len(PAGES) + len(LAUNCHERS)
    results.tabs.setCurrentIndex(PAGES.index("chart"))
    results.tabs.setCurrentIndex(PAGES.index("largest"))
    assert nav.back.isEnabled() and not nav.forward.isEnabled()
    nav.back.click()
    assert results.tabs.currentIndex() == PAGES.index("chart") and nav.forward.isEnabled()
    nav.forward.click()
    assert results.tabs.currentIndex() == PAGES.index("largest")
    row = nav._pages.index(len(PAGES) + LAUNCHERS.index("duplicates"))
    nav.list.setCurrentRow(row)
    assert results.tabs.currentIndex() == CLEANUP_TAB
    assert results.cleanup_pages.currentWidget() is results.duplicates
    assert nav.list.currentRow() == nav._pages.index(CLEANUP_TAB), "the list shows the open page"
    nav.list.setCurrentRow(nav._pages.index(PAGES.index("review")))
    assert results.tabs.currentWidget() is results.review_page and not requested, "the review queue is a page"
    for key in ("history", "tasks"):  # standard keeps these tools in the page menu: show them here
        nav.apply_profile(nav.profile.toggle_hidden(key))
    nav.list.setCurrentRow(nav._pages.index(PAGES.index("history")))
    assert requested == ["history"], "an empty history page asks the window to build it"
    nav.list.setCurrentRow(nav._pages.index(PAGES.index("tasks")))
    from je_file_tree.gui.task_center import TaskCenter
    assert results.tabs.currentWidget() is results.tasks_page
    assert results.tasks_page.findChild(TaskCenter) is not None, "the task center is a page of the workspace"
    nav.back.click()
    assert results.tabs.currentWidget() is results.history_page, "Back returns to the page shown before"


def test_overview_cards_open_their_page_or_tool_in_one_click(window, qapp, tmp_path):
    _source(window, tmp_path)
    results = window.results
    _wait(qapp, lambda: not results.cleanup.busy)
    results.tabs.setCurrentIndex(DASHBOARD_TAB)
    cards = results.dashboard.cards
    results.dashboard.render()
    assert all(button.isEnabled() for button in cards.buttons.values())
    assert cards.items["cleanable"].known and cards.items["review"].value == "0"
    cards.buttons["large"].click()
    assert results.tabs.currentIndex() == PAGES.index("largest")
    requested = []
    results.tool_requested.disconnect(window._open_tool)
    results.tool_requested.connect(requested.append)
    cards.buttons["media"].click()
    assert requested == ["media"], "an empty media page asks the window to open the survey"
    cards.buttons["review"].click()
    assert results.tabs.currentWidget() is results.review_page and requested == ["media"]


def test_problems_card_counts_large_temporary_folders(tmp_path):
    from je_file_tree.core.scanner import scan
    from je_file_tree.gui.scan_worker import analyse

    temp = tmp_path / "AppData" / "Local" / "Temp"
    temp.mkdir(parents=True)
    (temp / "big.tmp").write_bytes(b"x" * 4096)
    (tmp_path / "a.txt").write_bytes(b"a")
    outcome = analyse(scan(tmp_path))
    assert [row.path for row in outcome.temp] == [str(temp)]
    root = outcome.result.root
    card = next(card for card in insights(InsightSources(root=root, temp_folders=len(outcome.temp)), "B", tr)
                if card.key == "anomalies")
    assert card.value == "1" and tr("insight_temp", count="1") in card.detail


def test_media_is_a_workspace_page_that_holds_the_scan_until_closed(window, qapp, tmp_path):
    from je_file_tree.gui.media_distribution import MediaDialog
    from je_file_tree.gui.results_view import MEDIA_TAB

    _source(window, tmp_path)
    results = window.results
    _wait(qapp, lambda: not results.cleanup.busy)
    window._update_actions()
    results.tabs.setCurrentIndex(PAGES.index("largest"))
    nav = results.navigation
    assert "media" in PAGES and "media" not in LAUNCHERS
    nav.list.setCurrentRow(nav._pages.index(MEDIA_TAB))
    assert results.media_view() is None and not window.operation_busy, "passing through locks nothing"
    assert results.media_open.isVisibleTo(results.media_page)
    results.media_open.click()  # the page's own button asks the window to open the survey
    dialog = results.media_view()
    assert isinstance(dialog, MediaDialog) and results.tabs.currentWidget() is results.media_page
    assert not dialog.isWindow() and dialog in window._path_dialogs and window.operation_busy
    window.start_scan(str(tmp_path))
    assert window._worker is None, "a new scan waits while the media page holds the scan"
    results.tabs.setCurrentIndex(PAGES.index("chart"))
    window.show_media_distribution()  # opening it again shows the same page
    assert results.media_view() is dialog and results.tabs.currentWidget() is results.media_page
    dialog.reject()
    _wait(qapp, lambda: dialog not in window._path_dialogs)
    assert results.media_view() is None and not window.operation_busy
    assert results.tabs.currentIndex() == PAGES.index("chart"), "Close returns to the page shown before"
    assert results.media_waiting.isVisibleTo(results.media_page)


def test_review_queue_page_lists_removes_clears_and_opens_the_guarded_review(window, qapp, tmp_path, monkeypatch):
    from je_file_tree.core.review_queue import Source
    from je_file_tree.gui.review_page import ReviewPage

    _source(window, tmp_path)
    results = window.results
    _wait(qapp, lambda: not results.cleanup.busy)
    page = results.review_view()
    assert isinstance(page, ReviewPage) and page.model.rowCount() == 0 and not page.clear.isEnabled()
    root = results.outcome.result.root
    folder = next(child for child in root.children if child.name == "資料")
    other = next(child for child in root.children if child.name == "另一個")
    window.review_queue.add([folder, other], Source.MEDIA)  # chosen by hand in pictures and videos
    assert [row[0] for row in page.model.rows] == [folder, other]
    assert page.model.index(0, 0).data() == folder.path
    assert page.table.columnWidth(0) > 3 * page.table.columnWidth(1), "the path gets the room, not the empty state"
    assert page.model.index(0, 2).data() == tr("action_media_distribution")
    assert page.review.isEnabled() and page.clear.isEnabled() and not page.remove.isEnabled()
    # Through the selection model: ``selectRow`` reads the application's keyboard-modifier state, which
    # an earlier test in the same process can leave changed (failed on Windows CI in the full suite).
    page.table.selectionModel().select(page.model.index(1, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect
                                       | QItemSelectionModel.SelectionFlag.Rows)
    assert page.remove.isEnabled()
    page.remove.click()
    assert [row[0] for row in page.model.rows] == [folder], "removing only edits the list"
    assert (tmp_path / "來源" / "另一個" / "untouched").exists()
    reviewed = []
    monkeypatch.setattr(window, "move_to_trash", lambda nodes, **kwargs: reviewed.append((nodes, kwargs)))
    page.review.click()
    assert reviewed and reviewed[0][0] == [folder] and reviewed[0][1]["staged"] is not None, \
        "the button opens the same guarded review as the menu action"
    page.clear.click()
    assert page.model.rowCount() == 0 and window.review_queue.queue is None


def test_sidebar_opens_with_the_overview_first_in_captioned_sections(window, qapp, tmp_path):
    from je_file_tree.gui.i18n import tr
    from je_file_tree.gui.result_navigation import SECTION_ROLE
    from je_file_tree.gui.results_view import DASHBOARD_TAB, HISTORY_TAB

    _source(window, tmp_path)
    nav = window.results.navigation
    visible = [nav._pages[row] for row in range(nav.list.count()) if not nav.list.item(row).isHidden()]
    assert visible[0] == DASHBOARD_TAB, "the overview a scan lands on comes first"
    assert len(visible) <= 12, "standard mode keeps the everyday pages"
    captions = [nav.list.item(row).data(SECTION_ROLE) for row in range(nav.list.count())
                if not nav.list.item(row).isHidden() and nav.list.item(row).data(SECTION_ROLE)]
    assert captions == [tr("nav_group_" + key) for key in ("browse", "analyse", "clean", "tools")]
    nav.fold.click()
    assert not any(nav.list.item(row).data(SECTION_ROLE) for row in range(nav.list.count())), "icons only"
    nav.fold.click()
    window.results.tabs.setCurrentIndex(HISTORY_TAB)  # opened from a menu while kept out of the sidebar
    row = nav._pages.index(HISTORY_TAB)
    assert not nav.list.item(row).isHidden() and nav.list.currentRow() == row
    window.results.tabs.setCurrentIndex(DASHBOARD_TAB)
    assert nav.list.item(row).isHidden()


def test_ctrl_k_reaches_every_result_page_including_hidden_ones(window, qapp, tmp_path, monkeypatch):
    from je_file_tree.gui.command_palette import CommandPalette
    from je_file_tree.gui.i18n import tr
    from je_file_tree.gui.results_view import GIT_TAB
    _source(window, tmp_path)
    nav = window.results.navigation
    assert nav.list.item(nav._pages.index(GIT_TAB)).isHidden(), "Git is out of the standard sidebar"
    seen = {}

    def choose(dialog):
        seen["paths"] = [path for path, _action in dialog._commands]
        dialog.chosen = next(action for path, action in dialog._commands
                             if path == tr("palette_pages") + " › " + window.results.tabs.tabText(GIT_TAB))
        return 1

    monkeypatch.setattr(CommandPalette, "exec", choose)
    window.show_palette()
    assert window.results.tabs.currentIndex() == GIT_TAB
    assert len([path for path in seen["paths"] if path.startswith(tr("palette_pages"))]) >= 18


def test_overview_cards_keep_both_lines_at_any_text_size(window, qapp, tmp_path):
    _source(window, tmp_path)
    window.show()
    results = window.results
    results.tabs.setCurrentIndex(DASHBOARD_TAB)
    cards = results.dashboard.cards
    results.dashboard.render()
    try:
        for percent in (100, 175):
            text_size_controller().apply(percent)
            qapp.processEvents()
            short = {key: (button.height(), button.sizeHint().height()) for key, button in cards.buttons.items()
                     if button.height() < button.sizeHint().height()}
            assert short == {}, f"two lines need their full height at {percent} %"
    finally:
        text_size_controller().apply(100)


def test_the_overview_carries_on_the_home_pages_three_steps(window, qapp, tmp_path):
    _source(window, tmp_path)
    results = window.results
    results.tabs.setCurrentIndex(DASHBOARD_TAB)
    dashboard = results.dashboard
    dashboard.render()
    assert not dashboard.steps.isHidden() and dashboard.next_step.text() == tr("overview_next_step")
    dashboard.review_step.click()
    assert results.tabs.currentIndex() == PAGES.index("cleanup"), "step 3 is the clean-up review"
