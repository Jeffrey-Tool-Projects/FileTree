"""Phase 6 storage totals, comparable historical changes and live-only review handoff."""

from datetime import UTC, datetime, timedelta
import os
import threading

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from test_app_storage import _file
from test_cleanup import age_tree
from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core.app_storage import app_storage
from je_file_tree.core.cleanup import find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.history import ScanHistory
from je_file_tree.core.programs import Program
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.core.storage_attribution import attribute_storage
from je_file_tree.core.storage_growth import recent_growth
from je_file_tree.gui import cache_report
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.storage_breakdown import AttributionWorker, StorageBreakdown


def _usage(root, policy=None):
    policy = policy or CleanupPolicy()
    cancel = threading.Event()
    groups = find_cleanup(root, policy=policy)
    rows = app_storage(root, groups, policy, cancel)
    return {app.app: app for app in attribute_storage(root, rows, policy, cancel)}


@pytest.mark.parametrize("count_links", [True, False])
def test_disjoint_attribution_uses_scan_accounting_and_exclusions(tmp_path, count_links):
    binary = tmp_path / "Program Files/Google/Chrome/Application/app.exe"
    _file(binary, b"app")
    profile = tmp_path / "AppData/Local/Google/Chrome/User Data/Default"
    _file(profile / "Bookmarks", b"book")
    cache = profile / "Cache/Cache_Data"
    _file(cache / "data1", b"12345")
    os.link(cache / "data1", cache / "data2")
    _file(profile / "hidden/private", b"private")
    age_tree(tmp_path)
    root = scan(tmp_path, options=ScanOptions(count_hard_links=count_links)).root
    usage = _usage(root, CleanupPolicy(exclusions=("hidden",)))
    assert set(usage) == {"Chrome"}
    app = usage["Chrome"]
    assert app.binary == 3 and app.data == 4 and app.cache == (5 if count_links else 10)
    assert app.size == root.accounted_size - 7
    assert sum(part.named for part in app.parts) == 17
    candidate, = [part for part in app.parts if part.candidate]
    assert candidate.node.path == str(cache.parent)
    assert not any("hidden" in part.node.path for part in app.parts)
    cancel = threading.Event()
    cancel.set()
    assert attribute_storage(root, [], CleanupPolicy(), cancel) is None


def test_virtual_and_specialized_stores_are_read_only(tmp_path):
    for folder in ("AppData/Local/Packages/Foo/LocalState/ext4.vhdx", "AppData/Local/Docker/wsl/data/docker.vhdx",
                   "machines/Snapshots/image.vdi", "machines/disk.qcow2", "OneDrive - Example/b",
                   ".cache/huggingface/hub/model/snapshots/one/weights", "System Volume Information/p",
                   "SteamLibrary/steamapps/common/Example/engine.exe", "Android/sdk/platforms/android-1/engine"):
        _file(tmp_path / folder)
    root = scan(tmp_path).root
    apps = _usage(root)
    parts = [part for app in apps.values() for part in app.parts]
    assert sum(part.size for part in parts) == root.size
    assert {part.kind for part in parts if part.size} == {
        "storage_wsl", "storage_docker", "storage_snapshot", "storage_vm", "storage_cloud",
        "storage_models", "storage_system", "storage_games", "storage_sdk"}
    assert not any(part.candidate for part in parts)


def _history_fixture(tmp_path):
    source = tmp_path / "source"
    store = ScanHistory(tmp_path / "history")
    cache = source / "AppData/Local/pip/Cache"
    _file(cache / "child" / "file", b"a")
    _file(cache / "next", b"b")
    store.save(scan(source).root, options=ScanOptions())
    _file(cache / "child" / "file", b"abcdefghij")
    _file(cache / "next", b"bbb")
    age_tree(source)
    root = scan(source).root
    store.save(root, options=ScanOptions())
    return store, root


def test_growth_uses_distinct_files_in_saved_scans_and_current_candidates(tmp_path):
    store, root = _history_fixture(tmp_path)
    policy = CleanupPolicy()
    candidates = {n for g in find_cleanup(root) for n in g.nodes}
    assert len(candidates) == 1
    cancel = threading.Event()
    report = recent_growth(root, policy, candidates, store, cancel)
    assert report.difference == 11
    assert sorted(r.change for r in report.rows) == [2, 9]
    assert all(set(r.candidates) == candidates for r in report.rows)
    assert all(r.folder.is_in(root) for r in report.rows)
    assert recent_growth(root, policy, candidates, store, cancel, now=datetime.now(UTC) + timedelta(days=2)) is None
    store.save(root, options=ScanOptions(include_hidden=False))
    assert recent_growth(root, policy, candidates, store, cancel) is None
    assert recent_growth(root, policy, candidates, None, cancel) is None


def test_breakdown_navigation_and_growth_to_review(tmp_path, window, qapp):
    store, root = _history_fixture(tmp_path)
    cancel = threading.Event()
    policy = CleanupPolicy()
    rows = app_storage(root, find_cleanup(root), policy, cancel)
    worker = AttributionWorker(root, rows, policy, store, window)
    dialog = StorageBreakdown(worker, "B", False, window)
    try:
        dialog.resize(640, 480)
        dialog.show()
        _wait(qapp, lambda: dialog.growth.model().rowCount() == 2)
        dialog.apps.selectRow(0)
        dialog.detail.click()
        assert dialog.tabs.currentIndex() == 1
        assert dialog.app.currentData() == "pip"
        assert dialog.locations.model().rowCount() > 0
        dialog.tabs.setCurrentIndex(2)
        dialog.minimum.setValue(1)
        assert not dialog.growth.model().rowCount()
        dialog.minimum.setValue(0)
        dialog.growth.selectRow(0)
        assert dialog.review.isEnabled()
        dialog.review.click()
        assert dialog.requested == [rows[0].node]
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_only_fresh_cleanup_nodes_can_leave_storage_report(tmp_path, window, qapp, monkeypatch):
    store, root = _history_fixture(tmp_path)
    window.results.show_outcome(analyse(scan(root.path)))
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    candidate = panel.groups[0].nodes[0]
    requests = []
    monkeypatch.setattr(window, "move_to_trash", lambda nodes, **_options: requests.append(nodes))
    monkeypatch.setattr(cache_report, "configured_history", lambda _settings: store)

    def inspect(dialog):
        _wait(qapp, dialog.breakdown.isEnabled)
        dialog.breakdown.click()
        return dialog.result()

    def choose(dialog):
        _wait(qapp, lambda: dialog.locations.model().rowCount() > 0)
        dialog.tabs.setCurrentIndex(1)
        for i, row in enumerate(dialog.locations.model().rows()):
            dialog.locations.selectRow(i)
            assert dialog.review.isEnabled() == row.candidate
            if row.candidate:
                dialog.review.click()
                return dialog.result()
        pytest.fail("No candidate")

    monkeypatch.setattr(cache_report.CacheReportDialog, "exec", inspect)
    monkeypatch.setattr(StorageBreakdown, "exec", choose)
    window.show_cache_report()
    assert requests == [[candidate]]

    def stale(dialog):
        dialog.requested = [candidate.parent]
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(cache_report.CacheReportDialog, "exec", stale)
    window.show_cache_report()
    assert requests == [[candidate]]


def test_loaded_installations_do_not_sum_registered_sizes_or_double_count_nested_paths(tmp_path):
    _file(tmp_path / "custom/app.exe", b"main")
    _file(tmp_path / "custom/tool/tool.exe", b"sub")
    root = scan(tmp_path).root
    top = root.children[0]
    nested = next(n for n in top.children if n.name == "tool")
    programs = (Program("Example", "", "", "reg", top.path, 100000, top),
                Program("Helper", "", "", "reg", nested.path, 200000, nested))
    usage = attribute_storage(root, [], CleanupPolicy(), threading.Event(), programs=programs)
    assert {app.app: app.binary for app in usage} == {"Example": 4, "Helper": 3}


def test_breakdown_large_text_and_all_languages(tmp_path, window, qapp):
    from je_file_tree.gui.i18n import current_language, set_language

    original = current_language()
    menu = window.text_size_menu
    current = menu.controller.choice
    root = scan(tmp_path).root
    try:
        menu.choose(200)
        for code in ("en", "zh-TW", "zh-CN", "ko", "ja"):
            set_language(code)
            worker = AttributionWorker(root, [], CleanupPolicy(), None, window)
            dialog = StorageBreakdown(worker, "B", True, window)
            try:
                dialog.resize(640, 480)
                dialog.show()
                _wait(qapp, worker.isFinished)
                for tab in range(3):
                    dialog.tabs.setCurrentIndex(tab)
                    qapp.processEvents()
                    assert not dialog.grab().isNull() and dialog.width() == 640
                    for button in (dialog.review, dialog.show_tree, dialog.detail):
                        if button.isVisible():
                            assert button.width() >= button.minimumSizeHint().width(), (code, tab, button.text())
            finally:
                dialog.reject()
                dialog.shutdown()
                dialog.deleteLater()
    finally:
        set_language(original)
        menu.choose(current)


def test_runtime_versions_game_updates_and_profiles(tmp_path):
    for name in ("Program Files/dotnet/shared/Microsoft.NETCore.App/8.0.1/app.dll",
                 "Program Files/dotnet/shared/Microsoft.NETCore.App/9.0.1/app.dll",
                 "Games/steamapps/downloading/123/data", "AppData/Roaming/OldTool/config"):
        _file(tmp_path / name, b"item")
    apps = _usage(scan(tmp_path).root)
    assert apps["OldTool"].unmatched_profile
    assert {p.node.name for p in apps[".NET"].parts if p.size} == {"8.0.1", "9.0.1"}
    assert {p.kind for p in apps["Steam"].parts} == {"storage_game_update"}
    assert not any(p.candidate for app in apps.values() for p in app.parts)
    assert sum(app.size for app in apps.values()) == 16


def test_custom_period_and_app_growth(tmp_path):
    from je_file_tree.core.storage_growth import application_changes

    history, root = _history_fixture(tmp_path)
    end = datetime.now(UTC) + timedelta(days=3)
    cancel = threading.Event()
    report = recent_growth(root, CleanupPolicy(), set(), history, cancel,
                           now=end, start=end - timedelta(days=7))
    changes = application_changes(_usage(root).values(), report, cancel)
    assert changes["pip"] == 11
    assert not application_changes(_usage(root).values(), None, cancel)


def test_growth_ranking_drills_into_signed_components(tmp_path, window, qapp):
    source = tmp_path / "source"
    store = ScanHistory(tmp_path / "history")
    changes = {".cache/pip/one/data": (1, 11), ".cache/pip/two/data": (6, 2),
               ".gradle/caches/data": (90, 94), ".npm/_cacache/data": (5, 2)}
    for index in (0, 1):
        for name, sizes in changes.items():
            _file(source / name, b"x" * sizes[index])
        root = scan(source).root
        store.save(root, options=ScanOptions())
    worker = AttributionWorker(root, [], CleanupPolicy(), store, window)
    dialog = StorageBreakdown(worker, "B", False, window)
    try:
        _wait(qapp, lambda: worker.isFinished() and dialog.growth.model().rowCount() == 2)
        dialog.tabs.setCurrentIndex(2)
        assert not dialog.growth.wordWrap()
        assert dialog.growth.textElideMode() == Qt.TextElideMode.ElideMiddle
        chooser = dialog.growth_app
        assert [chooser.itemData(i) for i in range(1, chooser.count())] == ["pip", "Gradle", "npm"]
        assert dialog.apps.horizontalHeader().visualIndex(6) == 2
        chooser.setCurrentIndex(1)
        assert not dialog.only_growth.isChecked()
        assert [r.change for r in dialog.growth.model().rows()] == [10, -4]
        assert sum(r.change for r in dialog.growth.model().rows()) == worker.changes["pip"] == 6
        dialog.growth.selectRow(0)
        chooser.setCurrentIndex(3)
        assert [r.change for r in dialog.growth.model().rows()] == [-3]
        assert not dialog.review.isEnabled() and not dialog.show_tree.isEnabled()
        chooser.setCurrentIndex(0)
        assert dialog.growth.model().rowCount() == 4
    finally:
        dialog.shutdown()
        dialog.reject()


def test_conflicting_application_owners_are_not_ranked():
    from je_file_tree.core.node import Node
    from je_file_tree.core.storage_attribution import AppUsage, StoragePart
    from je_file_tree.core.storage_growth import Growth, GrowthReport, application_changes

    folder = Node("Shared", True)
    apps = [AppUsage(name, 0, 0, 0, 0, [StoragePart(folder, name, "storage_data")]) for name in ("A", "B")]
    report = GrowthReport(1, 2, 10, [Growth(folder, 1, 11, ())])
    assert application_changes(apps, report, threading.Event()) == {}


def test_a_scan_saved_at_the_very_instant_of_the_question_is_the_latest(tmp_path, monkeypatch):
    store, root = _history_fixture(tmp_path)
    latest = datetime.fromisoformat(store.read(root.path).entries[-1].saved)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return latest  # the question asked on the same clock tick as the save

    from je_file_tree.core import storage_growth
    monkeypatch.setattr(storage_growth, "datetime", Clock)
    candidates = {n for g in find_cleanup(root) for n in g.nodes}
    report = recent_growth(root, CleanupPolicy(), candidates, store, threading.Event())
    assert report is not None and report.difference == 11
