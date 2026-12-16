"""Check visible-only submission, inactive credentials and protected inspection."""

from dataclasses import replace
import os
import threading

import pytest
from PySide6.QtCore import Qt

from je_file_tree.core import cleanup_risk
from je_file_tree.core.cleanup import CleanupRisk, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.custom_rules import Guard
from je_file_tree.core.protected import PROGRAMS, Protection
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.cleanup_refresh import CleanupRefresh
from je_file_tree.gui.tree_model import NODE_ROLE
from test_cleanup import OLD, age_tree
from test_gui import _wait


def _file(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"captured")


@pytest.fixture
def checks(qapp, tmp_path):
    for name in ("first.dmp", "second.dmp", "third.dmp"):
        _file(tmp_path / name)
    age_tree(tmp_path)
    panel = CleanupPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        _wait(qapp, lambda: not panel.busy)
        yield panel
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


@pytest.mark.parametrize("hidden", [False, True])
def test_closed_group_never_reopens_during_filter_refresh(checks, qapp, hidden):
    panel = checks
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    panel.show()
    qapp.processEvents()
    view = panel.view
    group = panel.model.index(0, 0)
    assert view.isExpanded(group)
    view.collapse(group)
    reopened = []
    view.expanded.connect(lambda index: reopened.append(index.row()))
    if hidden:
        panel.hide()
    panel.tools.search.setText("second.dmp")
    panel.show()
    qapp.processEvents()
    assert not reopened
    assert not view.isExpanded(panel.model.index(0, 0))
    requests = []
    panel.review_requested.connect(requests.append)
    panel.tools.check_all()
    panel.review.click()
    assert [[node.name for node in batch] for batch in requests] == [["second.dmp"]]
    view.expand(panel.model.index(0, 0))
    panel.tools.search.clear()
    assert view.isExpanded(panel.model.index(0, 0))
    assert [node.name for node in panel._selected()] == ["second.dmp"]
    panel.close()


def test_collapse_all_survives_hidden_follow_refresh(checks, qapp, tmp_path):
    panel = checks
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    panel.show()
    qapp.processEvents()
    view = panel.view
    view.setCurrentIndex(panel.model.index(0, 0, panel.model.index(0, 0)))
    selected = panel._selected()[0].name
    view.collapseAll()
    assert panel.groups[0].key in panel.selection.collapsed
    panel.hide()
    assert panel.hold_results()
    new = tmp_path / "new.dmp"
    _file(new)
    os.utime(new, (OLD, OLD))
    panel.set_root(scan(tmp_path).root)
    _wait(qapp, lambda: not panel.busy)
    assert panel.groups[0].key in panel.selection.collapsed
    panel.show()
    qapp.processEvents()
    group = panel.model.index(0, 0)
    assert panel.model.rowCount(group) == 4
    assert not view.isExpanded(group)
    assert view.currentIndex() == group
    assert [node.name for node in panel._selected()] == [selected]
    view.expandAll()
    panel.refilter()
    assert view.isExpanded(panel.model.index(0, 0))
    panel.close()


def test_hidden_selection_is_restored_but_never_submitted(checks):
    panel = checks
    requests = []
    panel.review_requested.connect(requests.append)
    panel.tools.check_all()
    expected = set(panel._selected())
    assert len(expected) == 3
    panel.tools.search.setText("first.dmp")
    assert len(panel.selection.hidden) == 2 and "2 hidden" in panel.tools.total.text()
    panel.review.click()
    panel.select_all.click()
    assert [[n.name for n in batch] for batch in requests] == [["first.dmp"], ["first.dmp"]]
    panel.tools.search.setText("no such match")
    assert len(panel.selection.hidden) == 3 and not panel.review.isEnabled()
    panel.tools.search.clear()
    assert set(panel._selected()) == expected and not panel.selection.hidden
    panel.tools.search.setText("second.dmp")
    panel.tools.clear_hidden()
    panel.tools.search.clear()
    assert [n.name for n in panel._selected()] == ["second.dmp"]


def test_filter_and_follow_do_not_adopt_changed_new_or_deleted_items(checks, qapp, tmp_path):
    panel = checks
    panel.tools.check_all()
    panel.tools.search.setText("first")
    assert panel.hold_results()
    assert not panel._selected()
    (tmp_path / "second.dmp").write_bytes(b"replacement with different size")
    (tmp_path / "third.dmp").unlink()
    _file(tmp_path / "new.dmp")
    _file(tmp_path / "first-too.dmp")
    for name in ("new.dmp", "first-too.dmp", "second.dmp"):
        os.utime(tmp_path / name, (OLD, OLD))
    panel.set_root(scan(tmp_path).root)
    _wait(qapp, lambda: not panel.busy)
    assert not panel.selection.hidden
    assert [n.name for n in panel._selected()] == ["first.dmp"]
    panel.tools.search.clear()
    assert [n.name for n in panel._selected()] == ["first.dmp"]


def test_hidden_checks_across_deferred_and_live_results(checks, qapp, tmp_path):
    panel = checks
    panel.tools.check_all()
    panel.tools.search.setText("first")
    panel.defer.click()
    panel.tools.search.clear()
    assert len(panel._selected()) == 2
    panel.tools.kind.setCurrentIndex(3)
    assert len(panel.selection.hidden) == 2 and not panel._selected()
    assert panel.hold_results()
    panel.set_root(scan(tmp_path).root)
    _wait(qapp, lambda: not panel.busy)
    panel.restore.click()
    assert {n.name for n in panel._selected()} == {"second.dmp", "third.dmp"}


def test_protected_matches_are_visible_only_in_read_only_inspection(qapp, tmp_path, monkeypatch):
    protected = tmp_path / "kept.dmp"
    _file(protected)
    _file(tmp_path / "ordinary.dmp")
    age_tree(tmp_path)
    guard = Guard([Protection(str(protected), PROGRAMS)])
    monkeypatch.setattr(cleanup_risk, "Guard", lambda: guard)
    panel = CleanupPanel()
    panel.set_root(scan(tmp_path, options=ScanOptions(file_times=True)).root)
    try:
        _wait(qapp, lambda: not panel.busy)
        assert [n.name for group in panel.groups for n in group.nodes] == ["ordinary.dmp"]
        assert panel.proposal_summary == (1, 8)
        panel.tools.check_all()
        panel.tools.kind.setCurrentIndex(5)
        assert panel._listed[0].details.level == CleanupRisk.PROTECTED
        assert not panel.select_all.isEnabled() and not panel.review.isEnabled()
        item = panel.model.index(0, 0, panel.model.index(0, 0))
        assert item.data(NODE_ROLE) is None and not (item.flags() & Qt.ItemIsSelectable)
        panel.view.setCurrentIndex(item)
        assert "kept.dmp" in panel.details.toPlainText()
        assert "Recorded access" in panel.details.toPlainText()
        panel.tools.check_all()
        assert not panel._selected()
        panel.tools.kind.setCurrentIndex(0)
        assert [node.name for node in panel._selected()] == ["ordinary.dmp"]
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


def test_older_offline_ide_and_application_paths_keep_four_distinct_boundaries(tmp_path):
    paths = {
        ".cache/JetBrains/PyCharm2026.2/log": CleanupRisk.MANUAL,
        ".cache/Google/AndroidStudio2026.1/log": CleanupRisk.MANUAL,
        "Library/Logs/Google/AndroidStudio2026.1": CleanupRisk.MANUAL,
        "Library/Caches/Google/AndroidStudio2026.1/index": CleanupRisk.CONFIRM,
        "Library/Caches/Google/AndroidStudio2026.1/caches": CleanupRisk.CONFIRM,
        ".cache/pip": CleanupRisk.CONFIRM,
        ".config/VSCodium/CachedExtensionVSIXs": CleanupRisk.CONFIRM,
        ".cache/thumbnails": CleanupRisk.LOW,
        "AppData/Local/Chromium/User Data/Profile 1/Service Worker/CacheStorage": CleanupRisk.MANUAL,
    }
    for name in paths:
        _file(tmp_path / name / "data")
    for name in ("Library/Caches/Google/AndroidStudio2026.1/LocalHistory/old.dmp",
                 ".ssh/secret.dmp", "AppData/Local/Temp/Login Data", ".cache/npm/Cookies", "NotAnApp/index/keep"):
        _file(tmp_path / name)
    age_tree(tmp_path)
    root = scan(tmp_path).root
    matches = find_cleanup(root)
    assert {n.path: g.details.level for g in matches for n in g.nodes} == {
        str(tmp_path / name): risk for name, risk in paths.items()}
    policy = CleanupPolicy((RuleSetting("offline_cache", False, 30),))
    assert all("CacheStorage" not in n.path for g in find_cleanup(root, policy=policy) for n in g.nodes)
    cancel = threading.Event()
    cancel.set()
    assert cleanup_risk.partition_matches(matches, cancel) is None


def test_decision_reuse_revalidates_current_nodes_and_platform(tmp_path, monkeypatch):
    source = tmp_path / "known.dmp"
    _file(source)
    age_tree(tmp_path)
    cancel = threading.Event()
    matches = find_cleanup(scan(tmp_path).root)
    first = cleanup_risk.partition_matches(matches, cancel)
    assert first.candidates == matches and first.protected == []
    refreshed = find_cleanup(scan(tmp_path).root)
    second = cleanup_risk.partition_matches(refreshed, cancel, previous=first.decisions)
    assert second.candidates == refreshed and second.candidates != matches
    guard = Guard([Protection(str(source), PROGRAMS)])
    monkeypatch.setattr(cleanup_risk, "Guard", lambda: guard)
    third = cleanup_risk.partition_matches(refreshed, cancel, previous=second.decisions)
    assert third.candidates == []
    assert third.protected[0].nodes == refreshed[0].nodes


def test_empty_sensitive_directory_prevents_parent_being_suggested(tmp_path):
    (tmp_path / "role" / ".ssh").mkdir(parents=True)
    age_tree(tmp_path)
    assert not find_cleanup(scan(tmp_path).root)


def test_rule_change_disallows_carrying_live_check(checks):
    panel = checks
    panel.tools.check_all()
    state = CleanupRefresh(panel.view, panel._listed, panel.selection, set(), panel.groups)
    panel._groups = [replace(panel.groups[0], key="old_installers")]
    panel._rebuild()
    panel._restore_checks(state)
    assert not panel._selected() and not panel.selection.hidden


def test_paths_and_ancestor_filters_preserve_visible_review_scope(qapp, tmp_path):
    for name in ("alpha/a.dmp", "beta/b.dmp"):
        _file(tmp_path / name)
    age_tree(tmp_path)
    panel = CleanupPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        _wait(qapp, lambda: not panel.busy)
        panel.tools.check_all()
        panel.tools.search.setText("ALPHA")
        assert [n.name for n in panel._selected()] == ["a.dmp"]
        panel.tools.search.setText(os.path.join("beta", "b.dmp"))
        assert [n.name for n in panel._selected()] == ["b.dmp"]
        panel.defer.click()
        panel.tools.search.clear()
        panel.restore.click()
        assert [n.name for n in panel._selected()] == ["a.dmp"]
        assert {n.name for group in panel._listed for n in group.nodes} == {"a.dmp", "b.dmp"}
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


@pytest.mark.parametrize("boundary", [".ssh", ".gnupg", "IndexedDB", "LocalHistory"])
def test_nested_private_root_never_suggests_old_empty_children(tmp_path, boundary):
    from je_file_tree.core.multi_scan import scan_roots

    root = tmp_path / boundary / "profiles"
    (root / "keep").mkdir(parents=True)
    other = tmp_path / "other"
    other.mkdir()
    age_tree(tmp_path)
    assert not find_cleanup(scan(root).root)
    assert not find_cleanup(scan_roots([root, other]).root)


def test_guard_applies_to_scheduled_totals_cli_and_policy_preview(tmp_path, monkeypatch, qapp):
    from argparse import Namespace
    import time

    from je_file_tree.cli_reports import report_cleanup
    from je_file_tree.core.coverage import coverage_of
    from je_file_tree.core.recurring import capture
    from je_file_tree.gui.cleanup_policy_dialog import PolicyPreviewWorker

    protected = tmp_path / "kept.dmp"
    protected.write_bytes(b"protected")
    ordinary = tmp_path / "ordinary.dmp"
    ordinary.write_bytes(b"ordinary")
    age_tree(tmp_path)
    guard = Guard([Protection(str(protected), PROGRAMS)])
    monkeypatch.setattr(cleanup_risk, "Guard", lambda: guard)
    root = scan(tmp_path).root
    policy = CleanupPolicy()
    baseline = capture(root, policy, time.time())
    assert [row.path for row in baseline.candidates] == [str(ordinary)]
    report, code = report_cleanup(Namespace(cleanup_policy=policy, limit=10), root, coverage_of(root),
                                  threading.Event())
    assert code == 0 and report["count"] == 1 and report["bytes"] == ordinary.stat().st_size
    assert str(protected) not in str(report)
    preview = PolicyPreviewWorker(root, CleanupPolicy(exclusions=("*.dmp",)), policy, None)
    replies = []
    preview.ready.connect(replies.append)
    preview.run()
    assert replies[0].added == 1 and replies[0].size == ordinary.stat().st_size
    preview.deleteLater()
