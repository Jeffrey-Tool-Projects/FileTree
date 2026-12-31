"""Project rows remain read-only and route explicit review through the existing central handler."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QTableView

from test_project_review import build_workspace as build_workspace  # noqa: PLC0414 - shared fixture
from test_project_review import oversized_project as oversized_project  # noqa: PLC0414 - shared fixture
from test_projects import project_tree as project_tree  # noqa: PLC0414 - explicit fixture re-export
from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.projects import projects
from je_file_tree.core.scanner import scan
from je_file_tree.gui import i18n, window_dialogs
from je_file_tree.gui.inventory_tables import InventorySplit, PathTable
from je_file_tree.gui.projects import ProjectsDialog, ProjectsModel
from je_file_tree.gui.tables import SORT_ROLE
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE, SHARE_ROLE


def test_path_tables_use_spare_width_until_the_user_sets_a_width(qapp):
    table = PathTable()
    table.setModel(QStandardItemModel(1, 3, table))
    table.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    table.resize(1100, 230)
    table.show()
    try:
        qapp.processEvents()
        assert sum(table.columnWidth(i) for i in range(3)) == table.viewport().width()
        table.resize(320, 200)
        qapp.processEvents()
        assert table.columnWidth(0) >= text_scaled(200)
        assert table.horizontalScrollBar().maximum() > 0
        table.setColumnWidth(0, 192)
        table.resize(1000, 230)
        qapp.processEvents()
        assert table.columnWidth(0) == 192
    finally:
        table.close()
        table.deleteLater()


def test_inventory_tables_can_shrink_inside_a_scrolling_dialog(qapp):
    split = InventorySplit(QTableView(), QTableView())
    preferred, minimum = split.sizeHint().height(), split.minimumSizeHint().height()
    assert minimum <= preferred <= max(minimum, text_scaled(240))
    split.deleteLater()


def test_wrapped_summary_leaves_one_full_location_row_when_narrow(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.resize(580, 380)
    dialog.show()
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 8)
        dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        dialog.details.click()
        panel = dialog.locations
        panel.summary.setText("A long translated list of locations. " * 7)
        for width in (580, 1350, 610):
            dialog.resize(width, 380)
            for _ in range(5):
                qapp.processEvents()
            assert panel.summary.height() >= panel.summary.heightForWidth(panel.summary.width())
            assert panel.view.viewport().height() >= panel.view.verticalHeader().defaultSectionSize()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_model_breakdown_and_explicit_review(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    requested = []
    dialog.review_requested.connect(requested.append)
    try:
        _wait(qapp, lambda: not dialog.worker.isRunning())
        index = next(index for index in range(dialog.model.rowCount())
                     if dialog.model.row_at(index).node.name == "專案")
        selected = dialog.proxy.mapFromSource(dialog.model.index(index, 0))
        dialog.view.setCurrentIndex(selected)
        assert dialog.review.isEnabled()
        assert not dialog.model.flags(dialog.model.index(index, 0)) & Qt.ItemFlag.ItemIsEditable
        expected = list(dialog.model.row_at(index).reviewable.nodes)
        dialog.review_generated()
        assert requested == [expected] and not dialog.worker.isRunning()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_capped_project_explains_and_submits_only_the_largest_candidates(qapp, oversized_project):
    dialog = ProjectsDialog(oversized_project, "B", CleanupPolicy())
    requests = []
    dialog.review_requested.connect(requests.append)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 1000)
        dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        assert dialog.review.text() == i18n.tr("project_review_largest", shown=format_count(1000))
        tip = i18n.tr("project_review_subset", shown=format_count(1000), count=format_count(1001),
                      total=format_size(7299, "B"), size=format_size(7298, "B"))
        assert dialog.review.accessibleDescription() == dialog.review.toolTip() == tip
        dialog.view.setCurrentIndex(dialog.proxy.index(1, 0))
        assert dialog.review.text() == i18n.tr("project_review")
        assert dialog.review.accessibleDescription() != tip
        dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        dialog.review.click()
        submitted, = requests
        assert len(submitted) == 1000 and sum(node.size for node in submitted) == 7298
        assert [node.size for node in submitted[:2]] == [4100, 2200]
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_stop_and_close_ignore_queued_inventory(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    dialog.stop()
    _wait(qapp, lambda: not dialog.worker.isRunning())
    dialog._show(projects(project_tree))
    assert not dialog.model.rows() and not dialog.review.isEnabled()
    dialog.reject()
    dialog._show(projects(project_tree))
    assert not dialog.model.rows()
    dialog.deleteLater()


def test_location_selection_picks_the_recorded_node_without_requesting_review(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    selected, reviewed = [], []
    dialog.selected.connect(selected.append)
    dialog.review_requested.connect(reviewed.append)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 8)
        first = next(index for i in range(8) if (index := dialog.proxy.index(i, 0)).data(NODE_ROLE).name == "專案")
        dialog.view.setCurrentIndex(first)
        assert dialog.details.isEnabled() and dialog.locations.isHidden()
        dialog.details.click()
        panel = dialog.locations
        assert not panel.isHidden() and panel.model.rowCount() == 4
        assert panel.model.index(0, 0).data(NODE_ROLE).name == ".git"
        assert panel.model.index(0, 5).data() == i18n.tr("project_inventory_only")
        assert panel.model.index(0, 3).data(SHARE_ROLE) == 30 / first.data(NODE_ROLE).size
        assert format_size(dialog._chosen().reviewable.size) in panel.summary.text()
        panel.view.sortByColumn(2, Qt.SortOrder.AscendingOrder)
        index = panel.model.index(0, 5)
        node = index.data(NODE_ROLE)
        assert node.name == "conda-env" and index.data() == i18n.tr("project_eligible")
        panel.view.activated.emit(index)
        assert selected == [node] and not reviewed
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_location_preview_tracks_selection_filters_and_cancellation(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy(), partial=True)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 8)
        by_name = {index.data(NODE_ROLE).name: index for index in (dialog.proxy.index(i, 0) for i in range(8))}
        dialog.view.setCurrentIndex(by_name["nested"])
        assert dialog.details.isEnabled() and not dialog.review.isEnabled()
        dialog.details.click()
        panel = dialog.locations
        assert panel.model.rowCount() == 1 and panel.model.index(0, 6).data() == i18n.tr("project_partial")
        dialog.view.setCurrentIndex(by_name[".m2"])
        assert not panel.model.rowCount() and dialog.details.isEnabled()
        dialog.view.setCurrentIndex(by_name["專案"])
        assert panel.model.rowCount() == 4 and not dialog.review.isEnabled()
        dialog.filters.path.setText("nested")
        assert not panel.model.rowCount() and not dialog.review.isEnabled()
        _wait(qapp, lambda: dialog.model.rowCount() == 1)
        dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        assert panel.model.rowCount() == 1
        dialog.stop()
        assert not panel.model.rowCount() and not dialog.export_csv.isEnabled()
        dialog.details.click()
        assert panel.isHidden() and not dialog.details.isEnabled()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_main_window_supplies_policy_and_central_trash_handler(qapp, window, tmp_path, monkeypatch):
    _scanned(window, qapp, tmp_path)
    observed = []
    original = window_dialogs.ProjectsDialog
    def create(root, unit, policy, **kwargs):
        assert policy is window._cleanup_policy
        dialog = original(root, unit, policy, **kwargs)
        def execute():
            dialog.review_requested.emit([])
            return 0
        dialog.exec = execute
        return dialog
    monkeypatch.setattr(window_dialogs, "ProjectsDialog", create)
    monkeypatch.setattr(window, "move_to_trash", lambda nodes, **options: observed.append((nodes, options)))
    window.show_projects()
    assert observed == [([], {"review": True})], "a suggestion tool's batch goes through the review table"


def test_partial_coverage_label(qapp, project_tree):
    model = ProjectsModel()
    model.set_rows(projects(project_tree, partial=True).rows)
    assert model.index(0, 6).data() == "Incomplete"


def test_reviewable_filter_keeps_eligible_paths_and_restores_the_original_index(qapp, build_workspace):
    workspace, policy = build_workspace
    dialog = ProjectsDialog(scan(workspace).root, "auto", policy)
    reviewed = []
    dialog.review_requested.connect(reviewed.append)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 6)
        original = dialog._index
        dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        assert dialog.review.isEnabled()
        dialog.filters.reviewable.click()
        assert not dialog.review.isEnabled() and not dialog.locations_csv.isEnabled()
        dialog.filters.rank.setCurrentIndex(dialog.filters.rank.findData("reviewable"))
        _wait(qapp, lambda: dialog.model.rowCount() == 4)
        assert dialog.worker.source is original
        assert dialog.worker.query.reviewable_only
        assert dialog.view.horizontalHeader().sortIndicatorSection() == 10
        assert [dialog.proxy.index(i, 10).data(SORT_ROLE) for i in range(4)] == [390, 320, 250, 70]
        assert format_size(710) in dialog.status.text()
        dialog.view.setCurrentIndex(dialog.proxy.index(1, 0))
        dialog.details.click()
        assert dialog._chosen().node.name == "outer"
        assert dialog.locations.model.rowCount() == 2
        assert all(item.reviewable for item in dialog.locations.model.rows())
        dialog.filters.reset()
        assert not dialog.review.isEnabled() and not dialog.filters.reviewable.isChecked()
        _wait(qapp, lambda: dialog.model.rowCount() == 6)
        dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        assert dialog.locations.model.rowCount() == 4
        assert not reviewed
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


def test_project_filters_invalidate_review_and_summarise_all_matches(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    reviews = []
    dialog.review_requested.connect(reviews.append)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 8)
        original = dialog.worker
        index_snapshot = dialog._index
        assert index_snapshot is not None
        full = projects(project_tree)
        assert format_size(full.totals.size) in dialog.status.text()
        index = next(i for i in range(8) if dialog.proxy.index(i, 0).data(NODE_ROLE).name == "專案")
        dialog.view.setCurrentIndex(dialog.proxy.index(index, 0))
        assert dialog.review.isEnabled()
        dialog.filters.path.setText("專案/")
        assert not dialog.review.isEnabled() and not dialog.model.rowCount()
        dialog.review_generated()
        assert not reviews
        dialog.filters.kind.setCurrentIndex(dialog.filters.kind.findData("rust"))
        dialog.filters.rank.setCurrentIndex(dialog.filters.rank.findData("generated"))
        _wait(qapp, lambda: dialog.model.rowCount() == 1)
        dialog._received(original, full)
        assert dialog.model.rowCount() == 1 and dialog.model.row_at(0).node.name == "nested"
        assert dialog.worker.query.order == "generated" and dialog.view.horizontalHeader().sortIndicatorSection() == 4
        assert dialog.worker.source is index_snapshot and dialog._index is index_snapshot
        assert dialog.model.index(0, 7).data(SORT_ROLE) == dialog.model.row_at(0).node.size
        assert dialog.model.index(0, 8).data(SORT_ROLE) == 1
        dialog.filters.units.setCurrentText("B")
        dialog.filters.minimum.setText("0.5")
        _wait(qapp, lambda: dialog.status.text() == i18n.tr("search_range_size_error"))
        assert not dialog.model.rowCount() and not dialog.review.isEnabled()
        dialog.filters.minimum.setText("99999")
        _wait(qapp, lambda: not dialog.stop_button.isEnabled() and not dialog._delay.isActive())
        assert dialog.worker.query.min_size == 99999 and not dialog.model.rowCount()
        dialog.filters.reset()
        _wait(qapp, lambda: dialog.model.rowCount() == 8)
        assert dialog.worker.query.min_size == 0 and not dialog.worker.query.path
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


def test_filter_before_the_limit_and_stop_between_keystrokes(qapp):
    root = Node("recorded", True, children=[])
    for number in range(1001):
        node = Node(f"project-{number}", True, size=number, parent=root, children=[])
        node.children.append(Node("go.mod", False, size=number, parent=node))
        root.children.append(node)
        root.size += number
    dialog = ProjectsDialog(root, "auto", CleanupPolicy())
    selected = []
    dialog.selected.connect(selected.append)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 1000)
        assert format_count(1001) in dialog.status.text()
        assert all(row.node.name != "project-0" for row in dialog.model.rows())
        dialog.filters.path.setText("project-0")
        dialog.stop_button.click()
        assert not dialog._delay.isActive() and not dialog.review.isEnabled()
        assert dialog.status.text() == i18n.tr("scan_cancelled")
        dialog.stop_button.click()
        _wait(qapp, lambda: dialog.model.rowCount() == 1)
        dialog.view.activated.emit(dialog.proxy.index(0, 0))
        assert selected == [root.children[0]]
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_closing_with_a_pending_filter_cannot_restart_the_worker(qapp, project_tree):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    dialog.filters.path.setText("nested")
    dialog.reject()
    dialog.shutdown()
    dialog._start()
    assert not dialog._delay.isActive() and not dialog.worker.isRunning() and not dialog.review.isEnabled()
    dialog.deleteLater()
