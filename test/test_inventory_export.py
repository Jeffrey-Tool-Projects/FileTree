"""Dialog exports capture the active query and never outlive their owner or overwrite comparison inputs."""

import threading
from dataclasses import replace

import pytest
from PySide6.QtWidgets import QFileDialog

from test_gui import _wait
from test_inventory_csv import _read, codebase as codebase  # noqa: PLC0414 - shared fixture
from test_projects import project_tree as project_tree  # noqa: PLC0414 - shared fixture
from test_project_review import build_workspace as build_workspace  # noqa: PLC0414 - shared fixture
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.export import ReportInput
from je_file_tree.core.projects import ProjectInventory, ProjectQuery
from je_file_tree.core.scanner import scan
from je_file_tree.gui.dev_tools import DevToolsDialog
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.inventory_export import project_locations_writer, project_writer
from je_file_tree.gui.projects import ProjectsDialog


def _dialog(codebase, tools):
    root = scan(codebase).root
    return DevToolsDialog(root, "auto") if tools else ProjectsDialog(root, "auto", CleanupPolicy())


@pytest.mark.parametrize("limit", [1, 100])
def test_location_export_keeps_the_review_filter_in_preview_and_full_traversal(tmp_path, build_workspace, limit):
    workspace, policy = build_workspace
    source = ProjectInventory(scan(workspace).root, policy, location_limit=limit)
    query = ProjectQuery(reviewable_only=True)
    result = source.collect(query=query, limit=limit, build_index=True)
    path = tmp_path / "eligible.csv"
    assert project_locations_writer(source, query, result)(path, threading.Event()) == 3
    rows = _read(path)
    assert all(row["reviewable"] == "1" for row in rows)
    assert sum(int(row["size_bytes"]) for row in rows) == 710
    project_file = tmp_path / "projects.csv"
    assert project_writer(source, query, result)(project_file, threading.Event()) == 4
    assert all(int(row["reviewable_count"]) > 0 for row in _read(project_file))


def test_full_csvs_share_the_preview_cutoff_even_after_a_candidate_ages_in(tmp_path, build_workspace):
    workspace, policy = build_workspace
    root = scan(workspace).root
    source = ProjectInventory(root, policy, location_limit=1, as_of=1_780_000_000.0)
    tools = next(node for node in root.children if node.name == "tools")
    build = next(node for node in tools.children if node.name == "target")
    build.modified = source.as_of - 7 * 86400 + 1
    query = ProjectQuery(reviewable_only=True)
    result = source.collect(query=query, limit=1)
    assert result.matched == 3 and result.totals.location_count == 2
    later = replace(source, as_of=source.as_of + 2).collect(query=query)
    assert later.matched == 4 and later.totals.location_count == 3
    paths, projects = tmp_path / "paths.csv", tmp_path / "projects.csv"
    assert project_writer(source, query, result)(projects, threading.Event()) == 3
    assert project_locations_writer(source, query, result)(paths, threading.Event()) == 2
    assert sum(int(row["size_bytes"]) for row in _read(paths)) == result.totals.review_size == 320


@pytest.mark.parametrize("tools", [False, True])
def test_dialog_export_matches_current_inventory(qapp, tmp_path, codebase, tools, monkeypatch):
    dialog = _dialog(codebase, tools)
    target = tmp_path / "報表.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    button = dialog.export_csv
    try:
        _wait(qapp, button.isEnabled)
        if tools:
            dialog.view.setCurrentIndex(dialog.proxy.index(0, 0))
        else:
            dialog.filters.kind.setCurrentIndex(dialog.filters.kind.findData("go"))
            assert not button.isEnabled()
            _wait(qapp, button.isEnabled)
        button.click()
        _wait(qapp, lambda: button.worker is None)
        assert button.isEnabled() and str(target) in button.notice.full_text()
        rows = _read(target)
        if tools:
            assert len(rows) == 3 and {row["tool"] for row in rows} == {"pip", "cargo"}
        else:
            assert dialog.filters.isEnabled() and len(rows) == 2
            assert {row["kinds"] for row in rows} == {"go"}
            assert {row["included_in_totals"] for row in rows} == {"0", "1"}
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("indexed", [False, True])
def test_capped_preview_streams_the_same_full_query_from_the_recorded_tree(tmp_path, codebase, indexed, monkeypatch):
    source = ProjectInventory(scan(codebase).root)
    query = ProjectQuery(kinds=("go",))
    preview = source.collect(query=query, limit=1, build_index=indexed)
    if indexed:
        monkeypatch.setattr(ProjectInventory, "collect", lambda *_a, **_kw: pytest.fail("revisited the whole tree"))
    assert len(preview.rows) == 1 and preview.matched == 2
    target = tmp_path / "full.csv"
    assert project_writer(source, query, preview)(target, threading.Event()) == 2
    assert len(_read(target)) == 2


@pytest.mark.parametrize("row_limit,location_limit", [(1, 100), (1000, 1), (1000, 100)])
def test_project_location_writer_handles_both_limits_without_repeated_paths(tmp_path, project_tree, monkeypatch,
                                                                           row_limit, location_limit):
    inventory = ProjectInventory(project_tree, location_limit=location_limit)
    query = ProjectQuery(kinds=("python", "rust", "jvm"))
    preview = inventory.collect(query=query, limit=row_limit)
    if row_limit == 1000 and location_limit == 100:
        monkeypatch.setattr(ProjectInventory, "collect", lambda *_a, **_k: pytest.fail("unnecessary traversal"))
    target = tmp_path / "locations.csv"
    write = project_locations_writer(inventory, query, preview)
    assert write(target, threading.Event()) == preview.totals.location_count == 5
    rows = _read(target)
    assert len({row["path"] for row in rows}) == len(rows) == 5
    assert sum(int(row["size_bytes"]) for row in rows) == preview.totals.git + preview.totals.generated
    assert sum(int(row["size_bytes"]) for row in rows if row["reviewable"] == "1") == preview.totals.review_size


def test_project_location_export_tracks_active_filters(qapp, tmp_path, project_tree, monkeypatch):
    dialog = ProjectsDialog(project_tree, "auto", CleanupPolicy())
    target = tmp_path / "locations.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    try:
        button = dialog.locations_csv
        _wait(qapp, button.isEnabled)
        dialog.filters.kind.setCurrentIndex(dialog.filters.kind.findData("rust"))
        assert not button.isEnabled()
        _wait(qapp, button.isEnabled)
        button.click()
        assert not dialog.export_csv.isEnabled() and not dialog.filters.isEnabled()
        _wait(qapp, lambda: button.worker is None)
        row, = _read(target)
        assert row["project_path"] == row["owner_path"] and row["path"].endswith("target")
        assert dialog.export_csv.isEnabled() and str(target) in button.notice.full_text()
        dialog.filters.kind.setCurrentIndex(dialog.filters.kind.findData("maven_store"))
        _wait(qapp, dialog.export_csv.isEnabled)
        assert not button.isEnabled()
        dialog.export_csv.click()
        _wait(qapp, lambda: dialog.export_csv.worker is None)
        assert not button.isEnabled() and button.notice.isHidden()
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("close", [False, True])
def test_late_save_selection_is_discarded_after_closing_or_changing_query(qapp, tmp_path, codebase, close, monkeypatch):
    dialog = _dialog(codebase, False)
    target = tmp_path / "delayed.csv"
    target.write_bytes(b"keep")

    def choose(*_args):
        if close:
            dialog.reject()
        else:
            dialog.filters.path.setText("mobile")
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    try:
        _wait(qapp, dialog.export_csv.isEnabled)
        dialog.export_csv.click()
        assert dialog.export_csv.worker is None and target.read_bytes() == b"keep"
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_an_active_comparison_is_protected_even_if_it_changes_during_the_save_dialog(qapp, tmp_path, codebase,
                                                                                     monkeypatch):
    dialog = _dialog(codebase, True)
    target = tmp_path / "comparison.json"
    target.write_bytes(b"keep")
    inputs = [ReportInput(str(target), target.stat())]
    dialog._report_inputs = lambda requested: requested + tuple(inputs)

    def choose(*_args):
        inputs.clear()
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    try:
        _wait(qapp, dialog.export_csv.isEnabled)
        dialog.export_csv.click()
        _wait(qapp, lambda: dialog.export_csv.worker is None)
        assert target.read_bytes() == b"keep"
        assert tr("overview_scans_output") in dialog.export_csv.notice.full_text()
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("close", [False, True])
@pytest.mark.parametrize("locations", [False, True])
def test_stop_or_close_cancels_an_active_inventory_writer(qapp, tmp_path, codebase, close, monkeypatch, locations):
    dialog = _dialog(codebase, False)
    target = tmp_path / "cancelled.csv"
    started, stopped = threading.Event(), threading.Event()

    def write(_target, cancel):
        started.set()
        if cancel.wait(5):
            stopped.set()

    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    try:
        button = dialog.locations_csv if locations else dialog.export_csv
        other = dialog.export_csv if locations else dialog.locations_csv
        _wait(qapp, button.isEnabled)
        button.offer(write)
        button.click()
        _wait(qapp, started.is_set)
        assert not dialog.filters.isEnabled() and not dialog.review.isEnabled() and not other.isEnabled()
        if close:
            dialog.reject()
        else:
            button.click()
            _wait(qapp, lambda: button.worker is None)
            assert button.notice.full_text() == tr("saved_stopped") and dialog.filters.isEnabled()
            assert other.isEnabled()
        _wait(qapp, stopped.is_set)
        assert not target.exists()
    finally:
        dialog.shutdown()
        dialog.deleteLater()
