"""Controlled fixtures for personal storage, manual candidates and application totals."""

import os
import threading

import pytest

from test_cleanup import age_tree
from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.core.app_storage import app_storage
from je_file_tree.core.cleanup import find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui import cache_report
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import analyse


def _file(path, data=b"test"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_scoped_rules_and_unity_manual(tmp_path):
    apps = ["AppData/Roaming/Code/CachedConfigurations", "AppData/Roaming/VSCodium/CachedExtensionVSIXs",
            "Library/Caches/us.zoom.xos", "Library/Caches/com.apple.dt.Xcode",
            "AppData/Local/Google/Chrome/User Data/Default/Shared Dictionary/cache",
            "AppData/Local/Microsoft/Edge/User Data/Profile 1/Shared Dictionary/cache"]
    unity = ["AppData/Local/Unity/cache/upm/db", "Library/Caches/Unity/upm/db", ".cache/Unity/upm/db"]
    projects = {".stack-work": "stack.yaml", "dist-newstyle": "cabal.project",
                ".xwin-cache": "Cargo.toml", ".elixir_ls": "mix.exs"}
    for folder in apps + unity + ["Other/Shared Dictionary/cache", "AppData/Local/Unity/cache/upm/git-lfs",
                                  "AppData/Roaming/Code/User", "private/upm/db"]:
        _file(tmp_path / folder / "data")
    for folder, marker in projects.items():
        _file(tmp_path / marker / marker)
        _file(tmp_path / marker / folder / "data")
        _file(tmp_path / "private" / folder / "data")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    groups = find_cleanup(root)
    assert {n.path for g in groups for n in g.nodes} == (
        {str(tmp_path / d) for d in apps + unity} | {str(tmp_path / m / d) for d, m in projects.items()})
    group, = (g for g in groups if g.key == "unity_upm")
    assert group.details.risk == "manual" and group.details.minimum_age == 30
    policy = CleanupPolicy((RuleSetting("unity_upm", False, 30),))
    assert all(g.key != "unity_upm" for g in find_cleanup(root, policy=policy))


def test_personal_adobe_exclusions_and_cancellation(tmp_path):
    scopes = ["AppData/Roaming/Adobe/Common/Media Cache Files", "Library/Application Support/Adobe/Common/Peak"]
    personal = ["Apple/MobileSync/Backup", "Library/Application Support/MobileSync/Backup",
                "Library/Containers/com.apple.mail/Data/Library/Mail Downloads"]
    for folder in scopes + ["Notes/Media Cache Files", "AppData/Roaming/Adobe/Common/Other"]:
        for name in ("a.CFA", "b.pek", "c.ims", "important.txt"):
            _file(tmp_path / folder / name)
    for folder in personal:
        _file(tmp_path / folder / "copy.dmp")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    assert not find_cleanup(root)
    cancel = threading.Event()
    rows = app_storage(root, [], CleanupPolicy(), cancel)
    assert len(rows) == 9 and all(row.informational for row in rows)
    assert {row.node.path for row in rows if row.rule == "cache_media"} == {
        str(tmp_path / folder / name) for folder in scopes for name in ("a.CFA", "b.pek", "c.ims")}
    policy = CleanupPolicy(exclusions=(str(tmp_path / scopes[0]), str(tmp_path / personal[0] / "copy.dmp")))
    assert len(app_storage(root, [], policy, cancel)) == 5
    cancel.set()
    assert app_storage(root, [], policy, cancel) is None


def test_inventory_filters_and_optional_docker(tmp_path, window, qapp, monkeypatch):
    folder = tmp_path / "AppData/Roaming/Adobe/Common/Media Cache Files"
    _file(folder / "a.cfa")
    _file(tmp_path / ".cache/Unity/upm/db/data", b"x" * (1 << 20))
    age_tree(tmp_path)
    _file(folder / "new.pek")
    window.results.show_outcome(analyse(scan(tmp_path)))
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    calls = []

    def query(cancel):
        calls.append(not cancel.is_set())
        return {"Build Cache": "12GB", "Images": "8GB"}

    def inspect(dialog):
        assert dialog in window._path_dialogs
        dialog.resize(640, 480)
        dialog.show()
        _wait(qapp, lambda: dialog.model.rowCount() == 3)
        assert not calls
        dialog.limit.setValue(1)
        assert dialog._total == (1 << 20) + 8
        exceeded = dialog.excess.text()
        assert exceeded
        dialog.minimum.setValue(1)
        assert dialog.model.rowCount() == 1
        assert dialog.excess.text() != exceeded
        dialog.minimum.setValue(0)
        dialog.apps.setCurrentIndex(dialog.apps.findData("Adobe Premiere"))
        assert dialog.model.rowCount() == 2
        dialog.days.setValue(90)
        assert dialog.model.rowCount() == 1
        dialog.table.selectRow(0)
        assert str(folder / "a.cfa") in dialog.path.full_text()
        dialog.search.setText(".pek")
        assert not dialog.model.rowCount()
        dialog.query.click()
        _wait(qapp, dialog.query.isEnabled)
        assert "12GB" in dialog.docker_status.text()
        assert panel.proposal_summary == (1, 1 << 20)
        dialog.reject()
        return 0

    monkeypatch.setattr(cache_report, "docker_storage", query)
    monkeypatch.setattr(cache_report.CacheReportDialog, "exec", inspect)
    window.show_cache_report()
    assert calls == [True]


@pytest.mark.parametrize("scope, rule", [
    ("Apple/MobileSync/Backup", "cache_backup"),
    ("Library/Containers/com.apple.mail/Data/Library/Mail Downloads", "cache_mail"),
])
def test_partial_personal_storage_keeps_only_visible_siblings(tmp_path, scope, rule):
    folder = tmp_path / scope
    _file(folder / "exclude/data", b"private")
    _file(folder / "other/data", b"other")
    _file(folder / "nested/keep.pek", b"keep")
    _file(folder / "nested/exclude.txt", b"secret")
    root = scan(tmp_path).root
    policy = CleanupPolicy(exclusions=(str(folder / "exclude"), "exclude.txt"))
    rows = app_storage(root, [], policy, threading.Event())
    assert {r.node.path for r in rows} == {str(folder / "other"), str(folder / "nested/keep.pek")}
    assert sum(r.node.size for r in rows) == 9
    assert all(r.rule == rule and r.informational for r in rows)
    assert root.size == 22


@pytest.mark.parametrize("count_links", [True, False])
def test_report_uses_scan_accounting_in_filters_selection_and_budget(tmp_path, window, qapp, count_links):
    folder = tmp_path / "AppData/Roaming/Adobe/Common/Peak"
    size = 1 << 20
    _file(folder / "a.pek", b"x" * size)
    os.link(folder / "a.pek", folder / "b.pek")
    root = scan(tmp_path, options=ScanOptions(count_hard_links=count_links)).root
    dialog = cache_report.CacheReportDialog(root, [], CleanupPolicy(), "auto", False, window)
    try:
        dialog.show()
        _wait(qapp, lambda: dialog.model.rowCount() == 2)
        total = "1.0 MB" if count_links else "2.0 MB"
        assert dialog._total == root.accounted_size
        assert total in dialog.apps.itemText(dialog.apps.findData("Adobe Premiere"))
        dialog.limit.setValue(1)
        assert (dialog.excess.text() == tr("budget_within")) == count_links
        dialog.table.selectAll()
        assert dialog.status.text() == tr("cache_totals", count="2", size=total, selected=total)
        dialog.search.setText("b.pek")
        assert dialog.model.rowCount() == 1
        assert dialog.model.row_at(0).node.size == size
        assert dialog._total == (0 if count_links else size)
        assert dialog.model.index(0, 1).data() == ("0 B" if count_links else "1.0 MB")
        if count_links:
            assert dialog.model.index(0, 2).data() == "1.0 MB"
            dialog.table.selectRow(0)
            assert dialog.status.text() == tr("cache_totals", count="1", size="0 B", selected="0 B")
        dialog.search.clear()
        dialog.minimum.setValue(1)
        assert dialog.model.rowCount() == (1 if count_links else 2)
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()
