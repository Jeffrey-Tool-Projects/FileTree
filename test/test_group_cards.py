"""Grouped cards keep the real tree and route every decision through the existing owner."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPersistentModelIndex, QSettings, Qt
from PySide6.QtTest import QTest

from je_file_tree.core.cleanup import DETAILS, CleanupGroup
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.duplicates import DuplicateGroup, DuplicateResult
from je_file_tree.core.node import Node
from je_file_tree.core.operation_journal import BatchObservation
from je_file_tree.core.operations import MoveSummary
from je_file_tree.core.savings import Savings
from je_file_tree.core.scanner import scan
from je_file_tree.gui import cards, i18n
from je_file_tree.gui.cleanup_completion import CleanupCompletion
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.copy_comparison import CopyComparison
from je_file_tree.gui.duplicates_panel import DuplicatesPanel
from je_file_tree.gui.preview_pane import PreviewPane, PreviewWorker
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.tree_model import NODE_ROLE
from test_gui import _wait


@pytest.fixture
def group_panel(qapp, tmp_path, monkeypatch, request):
    settings = QSettings(str(tmp_path / "layout.ini"), QSettings.IniFormat)
    monkeypatch.setattr(cards, "_MODES", [settings])
    panel = request.param()
    root = Node("example", True, children=[])
    files = [Node(f"image_{row}.jpg", False, size=42, modified=100 + row, parent=root) for row in range(12)]
    root.children.extend(files)
    panel._root = root
    if isinstance(panel, CleanupPanel):
        panel._groups = [CleanupGroup("temp", files, 504, DETAILS["temp"])]
        panel._coverage = Coverage(504, 1, 0, 0, 0, frozenset())
    else:
        panel._groups = [DuplicateGroup(42, files)]
        panel._found = DuplicateResult(panel.groups, 12, 504, 0)
    panel._rebuild()
    if isinstance(panel, DuplicatesPanel):
        panel._update()
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    panel.resize(780, 590)
    panel.show()
    qapp.processEvents()
    yield panel, files
    panel.stop(wait=True)
    panel.close()


def _entry(panel, row):
    return panel.model.index(row, 0, panel.model.index(0, 0))


def _toggle(panel, row):
    rect = panel.view.visualRect(_entry(panel, row))
    QTest.mouseClick(panel.view.viewport(), Qt.LeftButton, pos=panel.view._check_box(rect).center())


def _selected(panel):
    return {index.data(NODE_ROLE) for index in panel.view.selectionModel().selectedRows()}


@pytest.mark.parametrize("group_panel", [CleanupPanel, DuplicatesPanel], indirect=True)
def test_keyboard_and_mouse_share_checks_and_switch_preserves_selection(group_panel, qapp):
    panel, files = group_panel
    assert panel.view.cards and not _selected(panel)
    _toggle(panel, 0)
    _toggle(panel, 1)
    assert _selected(panel) == set(files[:2])
    QTest.keyClick(panel.view, Qt.Key_Space)
    assert _selected(panel) == {files[0]}
    current = QPersistentModelIndex(panel.view.currentIndex())
    panel.view.setColumnWidth(0, 275)
    panel.actions.buttons[cards.DETAILS].click()
    qapp.processEvents()
    assert not panel.view.cards and not panel.view.isHeaderHidden()
    assert cards.card_settings().value(panel.actions.key) == cards.DETAILS
    assert _selected(panel) == {files[0]} and panel.view.currentIndex() == current
    group = panel.model.index(0, 0)
    panel.view.collapse(group)
    panel.actions.buttons[cards.TILES].click()
    assert panel.view.cards and not panel.view.isExpanded(group)
    assert panel.view.columnWidth(0) == 275
    QTest.mouseClick(panel.view.viewport(), Qt.LeftButton,
                     pos=panel.view._check_box(panel.view.visualRect(group)).center())
    assert panel.view.isExpanded(group)
    assert _selected(panel) == {files[0]}


@pytest.mark.parametrize("group_panel", [CleanupPanel], indirect=True)
def test_deferral_updates_proposals_without_losing_manual_review(group_panel):
    panel, files = group_panel
    requests = []
    panel.review_requested.connect(requests.append)
    _toggle(panel, 0)
    panel.defer.click()
    assert panel.proposal_summary == (11, 462) and files[0] not in panel.groups[0].nodes
    assert panel.reasons_for([files[0]])[files[0]].details.risk == "manual"
    assert not requests and not _selected(panel)
    _toggle(panel, 1)
    panel.review.click()
    assert requests == [[files[2]]]
    panel.restore.click()
    assert panel.proposal_summary == (12, 504) and _selected(panel) == {files[2]}
    assert files[0] not in _selected(panel), "Restoring a deferred file must not select it"
    panel.set_root(None)
    assert not panel.groups and not panel.restore.isEnabled()


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
def test_keeper_radio_and_comparison_are_explicit_and_rechecked(group_panel, monkeypatch):
    panel, files = group_panel
    estimates = []
    monkeypatch.setattr(panel, "_start_estimate", lambda: estimates.append(panel.groups[0].kept))
    _toggle(panel, 2)
    rect = panel.view.visualRect(_entry(panel, 1))
    QTest.mouseClick(panel.view.viewport(), Qt.LeftButton, pos=panel.view._keeper_box(rect).center())
    assert estimates == [files[1]] and panel.model.is_keeper(_entry(panel, 1))
    assert _selected(panel) == {files[2]}

    def compare(dialog):
        assert i18n.tr("group_suggestion") in dialog.left.description.toPlainText()
        assert not dialog.left.preview.enabled.isChecked()
        dialog.right.position.setValue(4)
        assert files[3].path in dialog.right.description.toPlainText()
        dialog.right.keep.click()
        return dialog.result()

    monkeypatch.setattr(CopyComparison, "exec", compare)
    panel.compare.click()
    assert estimates == [files[1], files[3]] and panel.model.is_keeper(_entry(panel, 3))
    assert _selected(panel) == {files[2]} and not panel.select_extra.isEnabled()


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
def test_keeper_and_checked_rows_remain_exclusive_in_both_views(group_panel, monkeypatch, qapp):
    panel, files = group_panel
    monkeypatch.setattr(panel, "_start_estimate", lambda: None)
    _toggle(panel, 0)
    _toggle(panel, 1)
    panel.choose_kept_copy()
    assert _selected(panel) == {files[0]}
    _toggle(panel, 1)
    QTest.keyClick(panel.view, Qt.Key_Space)
    assert _selected(panel) == {files[0]}
    panel.actions.buttons[cards.DETAILS].click()
    qapp.processEvents()
    panel.view.selectAll()
    assert _selected(panel) - {None} == set(files) - {files[1]}
    panel.view.selectionModel().setCurrentIndex(_entry(panel, 2), QItemSelectionModel.NoUpdate)
    panel.choose_kept_copy()
    assert _selected(panel) - {None} == set(files) - {files[1], files[2]}
    panel.view.selectAll()
    assert _selected(panel) - {None} == set(files) - {files[2]}


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
def test_stopping_panel_cancels_comparison_before_delayed_preview(group_panel, monkeypatch):
    panel, _ = group_panel
    panel.view.setCurrentIndex(_entry(panel, 1))
    started = []
    monkeypatch.setattr(PreviewPane, "_previewable", lambda pane: pane._node is not None)
    monkeypatch.setattr(PreviewWorker, "start", lambda worker: started.append(worker.captured))

    def compare(dialog):
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        for member in (dialog.left, dialog.right):
            member.preview.enabled.setChecked(True)
            assert member.preview._timer.isActive()
        panel.stop(wait=False)
        assert not dialog.isVisible()
        for member in (dialog.left, dialog.right):
            assert not member.preview._timer.isActive()
            member.position.setValue(3)
            member.preview._timer.timeout.emit()
            member.keep.click()
        assert not started and not dialog.choice.isValid()
        return dialog.result()

    monkeypatch.setattr(CopyComparison, "exec", compare)
    panel.compare_copies()
    assert panel._comparison is None and panel.groups[0].kept is None


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
def test_comparison_rejects_heuristics_and_stale_decisions(group_panel):
    panel, _ = group_panel
    entry = _entry(panel, 1)
    dialog = CopyComparison(entry, "auto", panel, exact=False)
    dialog.choose(entry)
    assert dialog.left.keep.isHidden() and not dialog.choice.isValid()
    dialog.close()
    dialog = CopyComparison(entry, "auto", panel, exact=True)
    panel.set_root(None)
    dialog.choose(QModelIndex())
    assert not dialog.choice.isValid()
    dialog.close()


@pytest.mark.parametrize("group_panel", [CleanupPanel], indirect=True)
def test_narrow_panel_exposes_hidden_actions_and_retains_top_row(group_panel, qapp):
    panel, _ = group_panel
    panel.resize(320, 400)
    qapp.processEvents()
    assert panel.actions.more.isVisible()
    panel.actions._fill_menu()
    assert panel.policy_button.text() in {action.text() for action in panel.actions.more.menu().actions()}
    panel.view.selectionModel().setCurrentIndex(_entry(panel, 4), QItemSelectionModel.NoUpdate)
    panel.view.scrollTo(_entry(panel, 4), panel.view.ScrollHint.PositionAtTop)
    qapp.processEvents()
    first = panel.view.indexAt(panel.view.viewport().rect().topLeft())
    panel.actions.set_mode(cards.DETAILS)
    qapp.processEvents()
    assert first.isValid() and panel.view.currentIndex() == _entry(panel, 4)


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_narrow_duplicate_controls_stay_available_in_each_language(group_panel, qapp, language):
    panel, _ = group_panel
    previous = i18n.current_language()
    try:
        i18n.set_language(language)
        panel.retranslate()
        panel.resize(360, 540)
        qapp.processEvents()
        assert panel.width() == 360
        for field in (panel.kind, panel.min_size, panel.start_button, panel.stop_button):
            assert panel.rect().contains(field.geometry()) and field.width() > 0
        assert panel.actions.more.isVisible()
        panel.actions._fill_menu()
        assert panel.link_extra.text() in {action.text() for action in panel.actions.more.menu().actions()}
    finally:
        i18n.set_language(previous)


def test_completion_report_rechecks_only_later_matching_scan(qapp, sample_tree):
    outcome = analyse(scan(sample_tree))
    root = outcome.result.root
    failed = next(node for node in root.children if not node.is_dir)
    panel = CleanupCompletion()
    baseline = replace(outcome.capacity, measured_at=10, free=1024)
    summary = MoveSummary(1, 0, 1, 512)
    estimate = Savings(700, 768, 0, 768, 1024, False)
    panel.show_summary(summary, root, baseline, estimate=estimate, failed=[failed])
    assert failed.path in panel.report_text() and "768 B" in panel.report_text()
    panel.observe(root, replace(baseline, measured_at=20, free=1536))
    _wait(qapp, lambda: panel._check is None)
    assert i18n.tr("group_observed") in panel.report_text() and "−256 B" in panel.report_text()
    panel.observe(root, replace(baseline, measured_at=15, free=999))
    assert panel._delta == 512
    panel.clear()
    assert panel.report_text() == "" and not panel._failures
    panel.close()


def test_batch_measurements_remain_distinct_from_later_scans(qapp, sample_tree):
    outcome = analyse(scan(sample_tree))
    root = outcome.result.root
    panel = CleanupCompletion()
    baseline = replace(outcome.capacity, measured_at=10, free=1000)
    summary = MoveSummary(1, 0, 0, 512)
    panel.show_summary(summary, root, baseline, observation=BatchObservation(768, 921, 921))
    assert "921 B" in panel.report_text() and "768 B" in panel.report_text()
    assert "0 B" in panel.batch.text()
    panel.observe(root, replace(baseline, measured_at=20, free=756))
    assert panel.report_text().count("−768 B") == 1
    assert "−244 B" in panel.space.text() and "921 B" in panel.batch.text()
    panel.show_summary(summary, root, baseline, observation=BatchObservation(None, None, 799))
    assert i18n.tr("size_unknown") in panel.batch.text() and "799 B" in panel.batch.text()
    assert "921 B" not in panel.report_text()
    panel.show_summary(summary, root, baseline)
    assert panel.batch.isHidden() and "799 B" not in panel.report_text()
    panel.close()


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
def test_three_copies_share_zoom_and_pin_without_deciding(group_panel, monkeypatch):
    panel, files = group_panel
    dialog = CopyComparison(_entry(panel, 2), "auto", panel, exact=False)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    assert dialog.middle.isHidden()
    dialog.zoom.setValue(175)
    dialog.three.click()
    assert dialog.middle.isVisible()
    assert dialog.middle.index().data(NODE_ROLE) is files[1]
    assert dialog.middle.preview.percent == 175
    dialog.zoom.setValue(250)
    assert all(m.preview.percent == 250 for m in (dialog.left, dialog.middle, dialog.right))
    dialog.pin.click()
    assert not dialog.left.position.isEnabled()
    dialog.left.position.setValue(4)
    assert dialog.left.position.value() == 1
    dialog.strategy.setCurrentIndex(dialog.strategy.findData("newest"))
    dialog.suggest.click()
    assert dialog.left.index().data(NODE_ROLE) is files[0]
    assert dialog.right.index().data(NODE_ROLE) is files[-1]
    dialog.right.position.setValue(2)
    assert dialog.middle.index().data(NODE_ROLE) is files[-1]
    assert dialog.right.index().data(NODE_ROLE) is files[1]
    dialog.middle.keep.click()
    assert not dialog.choice.isValid()
    monkeypatch.setattr(PreviewPane, "_previewable", lambda pane: pane._node is not None)
    dialog.middle.preview.enabled.setChecked(True)
    assert dialog.middle.preview._timer.isActive()
    dialog.three.click()
    assert not dialog.middle.preview._timer.isActive()
    assert dialog.middle.preview._node is None
    dialog.three.click()
    assert not dialog.middle.preview.enabled.isChecked()
    panel.set_root(None)
    assert not dialog.isVisible() and not dialog.choice.isValid()


@pytest.mark.parametrize("group_panel", [DuplicatesPanel], indirect=True)
def test_only_visible_third_member_can_be_kept(group_panel):
    panel, files = group_panel
    dialog = CopyComparison(_entry(panel, 1), "auto", panel, exact=True)
    dialog.middle.keep.click()
    assert not dialog.choice.isValid()
    dialog.three.click()
    dialog.middle.keep.click()
    assert dialog.choice.data(NODE_ROLE) is files[2]


def test_the_clean_up_row_keeps_three_actions_and_leads_with_review(qapp):
    panel = CleanupPanel()
    try:
        panel.resize(2400, 600)
        panel.actions.resize(2400, 40)
        panel.actions.fit()
        shown = [button for button in panel.actions.actions if not button.isHidden()]
        assert shown == [panel.review, panel.select_group, panel.select_all], "the rest wait in …, however wide"
        assert not panel.actions.more.isHidden() and panel.review.property("role") == "primary"
    finally:
        panel.deleteLater()
