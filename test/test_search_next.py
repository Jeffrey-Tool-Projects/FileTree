"""Combined predicates and preview-first batches on disposable local data only."""

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox, QTableView, QWidget

from test_gui import _wait
from je_file_tree.core import namespace_moves as moves
from je_file_tree.core import verified_copy as copies
from je_file_tree.core.cleanup import CleanupGroup, RuleDetails
from je_file_tree.core.copy_approval import CopyApproval
from je_file_tree.core.duplicates import DuplicateGroup
from je_file_tree.core.media_distribution import Issue, MediaFile
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.search import Query, search
from je_file_tree.core.search_terms import Observations, TermError
from je_file_tree.gui.copy_dialog import CopyDialog, CopyPreviewWorker
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.namespace_dialog import NamespaceDialog
from je_file_tree.gui.namespace_worker import NamespaceRequest
from je_file_tree.gui.results_view import ResultsView
from je_file_tree.gui.search_panel import SearchPanel
from je_file_tree.gui.tables import LargestFilesModel


def test_inline_combo():
    now = 10**9
    first = Node("Dog.MKV", False, size=2**30 + 1, modified=now - 30 * 86400)
    other = Node("Dog.mp4", False, size=2**30, modified=now)
    root = Node("root", True, children=[first, other])
    query = "Dog size:>1GB ext:mp4,mkv modified:30d"
    assert search(root, query, now=now).matches == [first]
    assert search(root, query.replace(">", ">="), now=now).matches == [first, other]
    assert not search(root, query, now=now + 1).matches
    data = Observations(
        media=[MediaFile(first, (3840, 2160), duration=3601), MediaFile(other, (1920, 1080), duration=3600)],
        cleanup=[CleanupGroup("cache", [first], first.size, RuleDetails(category="cache", risk="low"))],
        duplicates=[DuplicateGroup(1, [first, other])],
    )
    terms = "width:>=3840 duration:>60m duplicate:true cleanup:low cache:true"
    assert search(root, Query(terms, observations=data)).matches == [first]
    assert search(root, Query("duplicate:true", observations=data)).matches == [first, other]
    assert not search(root, terms).matches
    stale = Observations(media=[MediaFile(first, (3840, 2160), issue=Issue.CHANGED)])
    assert not search(root, Query("width:>=3840", observations=stale)).matches
    assert not search(Node("root", True, children=[Node("Dog.MKV", False)]), Query(terms, observations=data)).matches


@pytest.mark.parametrize("term", ["width:0.1", "duration:>m", "modified:3x", "size:>1XY", "ext:a,",
                                  "cache:false", "duplicate:", "cleanup:unknown", "empty:true " * 33,
                                  "namelen:1.5", "pathlen:>10kb", "alloc:>1XY", "namelen:"])
def test_bad_syntax(term):
    with pytest.raises(TermError):
        search(Node("root", True), term)


def test_allocated_size_and_name_and_path_lengths():
    compressed = Node("packed.bin", False, size=10 * 2**20, allocated=2**20)
    long_name = Node("x" * 120 + ".txt", False, size=10, allocated=4096)
    folder = Node("folder", True, children=[compressed, long_name])
    for child in folder.children:
        child.parent = folder
    root = Node("root", True, children=[folder])
    folder.parent = root
    assert search(root, "alloc:<=1MB size:>=10MB").matches == [compressed]
    assert search(root, "namelen:>100").matches == [long_name]
    assert search(root, "namelen:6").matches == [folder]
    deepest = len(long_name.path)
    assert search(root, f"pathlen:>={deepest}").matches == [long_name]
    assert search(root, "(namelen:>100 OR alloc:=1MB) AND NOT name:folder").matches == [compressed, long_name]


def test_inspection():
    empty = Node("folder", True)
    long = Node("😊" * 130, False)
    literal = Node("ext:mp4", False)
    root = Node("root", True, children=[empty, long, literal, Node("link", True, is_link=True),
                                        Node("partial", True, error="denied")])
    assert search(root, "empty:true").matches == [empty]
    assert search(root, "longpath:true").matches == [long]
    assert search(root, Query("ext:mp4", regex=True)).matches == [literal]


def test_gui_observations_and_saved(qapp):
    panel = SearchPanel(QTableView(), LargestFilesModel())
    node = Node("file", False)
    panel.set_root(Node("root", True, children=[node]))
    try:
        panel.box.setText("width:>")
        panel.rerun()
        assert not panel._save_button.isEnabled()
        panel.clear_conditions()
        next(a for a in panel.presets.menu().actions() if a.text().startswith("width:")).trigger()
        assert tr("inline_media") in panel.summary.text() and not panel.busy
        panel.save("wide")
        panel.clear_conditions()
        panel._load_saved()
        assert panel.box.text() == "width:>=3840"
        panel.observed("media", [MediaFile(node, (3840, 2160))])
        _wait(qapp, lambda: not panel.busy)
        assert panel.model.rowCount() == 1
        panel.set_root(Node("another", True))
        assert panel.model.rowCount() == 0 and tr("inline_media") in panel.summary.text()
    finally:
        panel.stop(wait=True)
        panel.close()


@pytest.fixture
def files(tmp_path, monkeypatch):
    source, target = tmp_path.resolve() / "source", tmp_path.resolve() / "target"
    source.mkdir()
    target.mkdir()
    for name in ("item.TXT", "other.txt"):
        (source / name).write_bytes(name.encode())
    monkeypatch.setattr(copies, "protected_places", lambda: ())
    monkeypatch.setattr(moves, "protected_places", lambda: ())
    return scan(source).root, target


@pytest.mark.parametrize("key", ["month", "year", "extension"])
def test_grouped_move(files, key):
    root, target = files
    plan = moves.prepare_namespace(root, root.children, directory=str(target), group_by=key)
    date = datetime.fromtimestamp(root.children[0].modified)
    group = {"month": date.strftime("%Y-%m"), "year": date.strftime("%Y"), "extension": "txt"}[key]
    assert all(Path(item.destination).parent == target / group and item.create_group for item in plan.items)
    assert not list(target.iterdir())
    result = moves.execute_namespace(plan)
    assert len(result.moved) == 2 and not result.failed
    for node in root.children:
        assert (target / group / node.name).read_bytes() == node.name.encode()


def test_arrival_and_conflict(files):
    root, target = files
    plan = moves.prepare_namespace(root, root.children, directory=str(target), group_by="extension")
    (target / "txt").mkdir()
    item = target / "txt" / root.children[0].name
    item.write_bytes(b"arrival")
    result = moves.execute_namespace(plan)
    assert len(result.failed) == 2 and not result.moved
    assert item.read_bytes() == b"arrival"
    plan = moves.prepare_namespace(root, root.children, directory=str(target), group_by="extension")
    assert plan.items[0].reason == "collision"


def test_space_rechecked(files, monkeypatch):
    root, target = files
    plan = copies.prepare_copy(root, root.children, str(target), copy_only=True)
    assert all(not item.reason for item in plan.items)
    with pytest.raises(ValueError, match="copy-only"):
        moves.execute_namespace(plan)
    monkeypatch.setattr(copies.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    assert copies.copy_folders(plan).failed and not list(target.iterdir())
    plan = copies.prepare_copy(root, root.children, str(target), copy_only=True)
    assert all(item.reason == "space" for item in plan.items)


def test_group_invalidates_approval(qapp, files):
    root, target = files
    parent = QWidget()
    dialog = NamespaceDialog(root, root.children, "auto", parent, rename=False)
    try:
        dialog.destination.setText(str(target))
        dialog._query()
        _wait(qapp, lambda: dialog.plan is not None)
        assert dialog.apply_button.isEnabled()
        dialog.group_by.setCurrentIndex(1)
        assert dialog.plan is None and not dialog.apply_button.isEnabled()
    finally:
        dialog.shutdown()
        dialog.reject()


def test_batch_copy_keep_and_csv(qapp, files, monkeypatch):
    root, target = files
    parent = QWidget()
    dialog = CopyDialog(root, root.children, "auto", parent, copy_only=True)
    try:
        dialog.destination.setText(str(target))
        dialog._query()
        _wait(qapp, lambda: dialog.plan is not None)
        assert dialog.apply_button.isEnabled() and not list(target.iterdir())
        monkeypatch.setattr(QMessageBox, "exec", lambda _: QMessageBox.StandardButton.Yes)
        dialog._apply()
        _wait(qapp, lambda: dialog._reported)
        assert dialog.finish_button.isHidden() and dialog.approval is None
        assert len(dialog.operation.result.verified) == 2
        assert not CopyApproval(tuple(dialog.operation.result.verified)).matches(root, root.children)
        for node in root.children:
            assert (target / node.name).read_bytes() == Path(node.path).read_bytes()
        output = target / "report.csv"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(output), ""))
        dialog._export()
        with output.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        assert len(rows) == 3 and rows[1][-1] == tr("batch_success")
    finally:
        dialog.shutdown()
        dialog.reject()


def test_copy_arriving_file_not_claimed_as_partial(files, monkeypatch):
    root, target = files
    plan = copies.prepare_copy(root, root.children, str(target), copy_only=True)

    def arrival(_source, destination, *_args, **_kwargs):
        Path(destination).write_bytes(b"concurrent")
        raise FileExistsError(destination)

    monkeypatch.setattr(copies, "copy_file", arrival)
    result = copies.copy_folders(plan)
    assert result.failed and not result.partial
    assert Path(plan.items[0].destination).read_bytes() == b"concurrent"
    assert all(Path(node.path).read_bytes() == node.name.encode() for node in root.children)


def test_changed_file_prevents_new_directory(files):
    root, target = files
    node = root.children[0]
    plan = moves.prepare_namespace(root, [node], directory=str(target), group_by="extension")
    Path(node.path).write_bytes(b"replacement")
    assert moves.execute_namespace(plan).failed
    assert not list(target.iterdir())


def test_inline_predicates_do_not_add_separator_spaces():
    normal = Node("foo bar.txt", False, size=10)
    spaced = Node("foo  bar.txt", False, size=10)
    root = Node("root", True, children=[normal, spaced])
    for text in ("foo ext:txt bar", "foo ext:txt size:10 bar", "ext:txt foo bar", "foo bar ext:txt"):
        assert search(root, text).matches == [normal]
    assert search(root, "foo  bar ext:txt").matches == [spaced]


def test_cross_volume_preview_excludes_same_drive_before_checking_space(files, monkeypatch, qapp):
    scanned, target = files
    source = Path(scanned.path)
    for name, size in (("remote", 10), ("local", 100)):
        (source / name).mkdir()
        (source / name / "child").write_bytes(bytes(size))
    root = scan(source).root
    folders = tuple(n for n in root.children if n.is_dir)
    original = moves._target_reason

    def volume(source, destination, node, *args):
        reason = original(source, destination, node, *args)
        return reason or ("volume" if node.name == "remote" else "")

    monkeypatch.setattr(moves, "_target_reason", volume)
    monkeypatch.setattr(copies.shutil, "disk_usage", lambda _: SimpleNamespace(free=20))
    request = NamespaceRequest(root, folders, str(target), None, "skip")
    parent = QWidget()
    plan = CopyPreviewWorker(request, parent)._prepare(request)
    assert {item.node.name: item.reason for item in plan.items} == {"remote": "", "local": "same_volume"}
    assert not list(target.iterdir())


def test_search_receives_verified_different_suffix_results_only(qapp, tmp_path):
    for name in ("a.bin", "b.txt"):
        (tmp_path / name).write_bytes(b"match")
    root = scan(tmp_path).root
    view = ResultsView()
    panel = view.duplicates
    try:
        view.search.set_root(root)
        view.search.box.setText("duplicate:true")
        panel.set_root(root)
        panel.kind.setCurrentIndex(panel.kind.findData("other_suffix"))
        panel.min_size.setCurrentIndex(0)
        panel.start()
        assert view.search.observations.duplicates is None
        _wait(qapp, lambda: not panel.running and not view.search.busy)
        assert view.search.observations.duplicates is panel.groups
        _wait(qapp, lambda: view.search.model.rowCount() == 2)
        panel.kind.setCurrentIndex(panel.kind.findData("photos"))
        assert view.search.observations.duplicates is None
        _wait(qapp, lambda: view.search.model.rowCount() == 0)
    finally:
        view.search.stop(wait=True)
        panel.stop(wait=True)
        view.close()
        view.deleteLater()


@pytest.mark.parametrize("mode", ["rename", "move", "copy"])
def test_batch_panes_keep_pairs_and_report_actual_results(qapp, files, monkeypatch, mode):
    root, target = files
    parent = QWidget()
    dialog = (CopyDialog(root, root.children, "auto", parent, copy_only=True) if mode == "copy"
              else NamespaceDialog(root, root.children, "auto", parent, rename=mode == "rename"))
    try:
        if mode != "rename":
            (target / "item.TXT").write_bytes(b"existing")
            dialog.destination.setText(str(target))
            dialog._query()
        _wait(qapp, lambda: dialog.plan is not None)
        left, right = dialog.view, dialog.target_view
        assert left.isColumnHidden(2) and right.isColumnHidden(0)
        assert not right.isColumnHidden(4) and right.isColumnHidden(5)
        pairs = {item.source: item.destination for item in dialog.plan.items}
        left.selectRow(0)
        chosen = left.model().index(0, 1).data()
        right.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        assert left.selectionModel().selectedRows(1)[0].data() == chosen
        assert right.selectionModel().selectedRows(3)[0].data() == pairs[chosen]
        for i in range(2):
            assert right.model().index(i, 3).data() == pairs[left.model().index(i, 1).data()]
        monkeypatch.setattr(QMessageBox, "exec", lambda _: QMessageBox.StandardButton.Yes)
        dialog._apply()
        _wait(qapp, lambda: dialog._reported)
        assert not right.isColumnHidden(5)
        actual = {left.model().index(i, 1).data(): right.model().index(i, 5).data() for i in range(2)}
        assert actual == {src: outcome for src, _, outcome in dialog.records}
        assert list(actual.values()).count(tr("batch_success")) == (2 if mode == "rename" else 1)
        if mode != "rename":
            assert (target / "item.TXT").read_bytes() == b"existing"
    finally:
        dialog.shutdown()
        dialog.reject()


def test_batch_pane_scroll_and_invalidation(qapp, files):
    root, target = files
    source = Path(root.path)
    for number in range(50):
        (source / f"photo-{number}.jpg").write_bytes(b"original")
    root = scan(source).root
    parent = QWidget()
    dialog = NamespaceDialog(root, root.children, "auto", parent, rename=False)
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.destination.setText(str(target))
        dialog._query()
        dialog.show()
        _wait(qapp, lambda: dialog.plan is not None and dialog.view.verticalScrollBar().maximum() > 0)
        left, right = dialog.view, dialog.target_view
        for view in (left, right):
            bar = view.verticalScrollBar()
            bar.setValue(bar.maximum() if view is left else 2)
            assert left.rowAt(0) == right.rowAt(0) > 0
            assert left.rowViewportPosition(bar.value()) == right.rowViewportPosition(bar.value())
        right.selectRow(3)
        assert left.selectionModel().selectedRows(1)[0].row() == 3
        dialog.destination.clear()
        assert left.model().rowCount() == right.model().rowCount() == 0
        assert not dialog.apply_button.isEnabled()
    finally:
        dialog.shutdown()
        dialog.reject()


def test_batch_cancel_before_first_pair_matches_export(qapp, files, monkeypatch):
    root, _ = files
    parent = QWidget()
    dialog = NamespaceDialog(root, root.children, "auto", parent, rename=True)
    try:
        _wait(qapp, lambda: dialog.plan is not None)
        monkeypatch.setattr(QMessageBox, "exec", lambda _: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr("je_file_tree.gui.namespace_worker.execute_namespace",
                            lambda *_args, **_kw: moves.NamespaceResult(canceled=True))
        dialog._apply()
        _wait(qapp, lambda: dialog._reported)
        assert dialog.records[0][2] == tr("batch_pending")
        assert dialog.model.index(0, 5).data() == tr("batch_pending")
    finally:
        dialog.shutdown()
        dialog.reject()



@pytest.mark.parametrize("mode", ["rename", "move", "copy", "stop", "close", "queued_stop"])
def test_approved_queue_pause_and_stop(qapp, files, monkeypatch, mode):
    root, target = files
    parent = QWidget()
    dialog = (CopyDialog(root, root.children, "auto", parent, copy_only=True) if mode == "copy"
              else NamespaceDialog(root, root.children, "auto", parent, rename=mode == "rename"))
    reader = QThread()
    try:
        if mode != "rename":
            dialog.destination.setText(str(target))
            dialog._query()
        _wait(qapp, lambda: dialog.plan is not None and not dialog.worker.isRunning())
        monkeypatch.setattr(QMessageBox, "exec", lambda _: QMessageBox.StandardButton.Yes)
        reader.start()
        monkeypatch.setattr(dialog, "pending_source_workers", lambda: (reader,))
        dialog._apply()
        assert not dialog.operation.isRunning()
        if mode == "queued_stop":
            dialog.stop()
            assert dialog._reported and reader.isRunning()
            reader.quit()
        else:
            dialog.pause_button.click()
            assert dialog.queue_label.text() == tr("batch_paused_waiting")
            reader.quit()
            _wait(qapp, lambda: dialog.operation.cancel.parked.is_set()
                  and tr("batch_paused") in dialog.queue_label.text())
            assert not list(target.iterdir())
            assert all(Path(node.path).exists() for node in root.children)
            if mode == "close":
                dialog.reject()
                _wait(qapp, lambda: not dialog.operation.isRunning() and not dialog._finish_waiting)
                assert not list(target.iterdir())
                return
            if mode == "stop":
                dialog.stop_button.click()
            else:
                dialog.pause_button.click()
        _wait(qapp, lambda: dialog._reported and not dialog.operation.isRunning())
        if mode in ("stop", "queued_stop"):
            assert dialog.operation.result.canceled
            assert all(row[2] == tr("batch_pending") for row in dialog.records)
            assert not list(target.iterdir())
        else:
            assert all(row[2] == tr("batch_success") for row in dialog.records)
            assert all(Path(row[1]).exists() for row in dialog.records)
        assert not dialog.pause_button.isEnabled()
    finally:
        reader.quit()
        reader.wait()
        dialog.shutdown()
        dialog.reject()


@pytest.mark.parametrize("mode", ["move", "copy"])
def test_batch_pause_between_pairs_revalidates_late_collision(files, mode):
    root, target = files
    if mode == "copy":
        plan = copies.prepare_copy(root, root.children, str(target), copy_only=True)
        perform = copies.copy_folders
    else:
        plan = moves.prepare_namespace(root, root.children, directory=str(target))
        perform = moves.execute_namespace
    first, second = plan.items

    queue = moves.BatchQueue(lambda _: None)

    def pause(*_):
        if not queue.paused and not Path(second.destination).exists():
            queue.toggle()

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(perform, plan, cancel=queue, progress=pause)
        try:
            assert queue.parked.wait(5)
            assert Path(first.destination).read_bytes() == first.node.name.encode()
            assert not Path(second.destination).exists()
            Path(second.destination).write_bytes(b"new arrival")
            queue.toggle()
            result = task.result(timeout=5)
            assert result.failed[0][0] == second
            assert Path(second.destination).read_bytes() == b"new arrival"
            assert Path(second.source).read_bytes() == second.node.name.encode()
            assert len(result.verified if mode == "copy" else result.moved) == 1
        finally:
            queue.set()
