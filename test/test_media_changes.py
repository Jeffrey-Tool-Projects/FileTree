"""Changed media must be rebound to the new listing without inheriting old approval."""

import threading

import pytest
from PIL import Image
from PySide6.QtCore import Qt

from je_file_tree.core.media_distribution import Issue, MediaReaders, media_distribution
from je_file_tree.core.refresh import refill
from je_file_tree.core.review_queue import Source
from je_file_tree.core.scanner import scan
from je_file_tree.gui import media_distribution as gui
from je_file_tree.gui.scan_worker import analyse
from test_gui import _wait, window as window  # noqa: PLC0414


def _picture(path, width):
    Image.new("RGB", (width, 10)).save(path)


def test_rebind_reads_only_changed_entries_and_leaves_other_failures_alone(tmp_path):
    for name in ("changed", "good", "broken", "gone"):
        _picture(tmp_path / f"{name}.png", 21 if name == "broken" else 20)
    root = scan(tmp_path).root
    _picture(tmp_path / "changed.png", 40)
    reads = []

    def picture(stream, size, suffix, cancel):
        with Image.open(stream) as img:
            reads.append(img.width)
            if img.width == 21:
                raise ValueError
            return img.size

    readers = MediaReaders(picture, None)
    cancel = threading.Event()
    before = media_distribution(root, readers, cancel)
    assert any(e.issue == Issue.CHANGED for e in before.entries)
    plan = before.changed_plan()
    assert plan.folders == (root,)
    (tmp_path / "gone.png").unlink()
    assert refill(root, scan(tmp_path).root) is not None
    reads.clear()
    after = media_distribution(root, readers, cancel, changes=plan)
    assert reads == [40]
    assert all(e.node in root.children for e in after.entries)
    assert len(after.entries) == 3 and after.unknown == 1
    assert {e.resolution for e in after.entries} == {(20, 10), (40, 10), None}
    assert not after.changed_plan().folders


def test_changed_button_refreshes_listing_and_opens_unselected_results(window, qapp, tmp_path, monkeypatch):
    folder = tmp_path / "photos"
    folder.mkdir()
    path = folder / "photo.png"
    _picture(path, 20)
    window.results.show_outcome(analyse(scan(folder)))
    window._update_actions()
    root = window.results.tree_model.root
    old = root.children[0]
    window.review_queue.add([old], Source.MEDIA)
    _picture(path, 60)
    visits = []

    def inspect(dialog):
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        if not visits:
            visits.append("old")
            dialog.mode.setCurrentIndex(dialog.mode.findData(True))
            dialog.cache.setChecked(False)
            dialog.readers.setCurrentIndex(dialog.readers.findData(1))
            dialog.read.click()
            _wait(qapp, lambda: dialog.worker is None)
            assert dialog.distribution.entries[0].issue == Issue.CHANGED
            dialog.changed.click()
        else:
            _wait(qapp, lambda: dialog.distribution is not None)
            entry, = dialog.distribution.entries
            visits.append((entry.resolution, entry.node, dialog.requested_trash, dialog._selected_files(),
                           dialog.mode.currentData(), dialog.cache.isChecked(), dialog.readers.currentData()))
            dialog.reject()
        return dialog.result()

    monkeypatch.setattr(gui.MediaDialog, "exec", inspect)
    window.show_media_distribution()
    _wait(qapp, lambda: len(visits) == 2)
    assert visits[1] == ((60, 10), root.children[0], [], [], True, False, 1)
    assert not window.review_queue.queue.plan().sources
    assert old.parent is None and root.size == path.stat().st_size

@pytest.mark.parametrize("during_scan", [False, True])
def test_replaced_source_folder_does_not_reopen_or_replace_results(window, qapp, tmp_path, monkeypatch, during_scan):
    from je_file_tree.gui import folder_refresh

    folder = tmp_path / "photos"
    folder.mkdir()
    _picture(folder / "photo.png", 20)
    window.results.show_outcome(analyse(scan(folder)))
    window._update_actions()
    root = window.results.tree_model.root
    old = root.children[0]

    def swap():
        folder.rename(tmp_path / "old")
        folder.mkdir()
        _picture(folder / "photo.png", 90)

    def swapped_scan(*args, **kwargs):
        result = scan(*args, **kwargs)
        swap()
        return result

    if during_scan:
        monkeypatch.setattr(folder_refresh, "scan", swapped_scan)
    else:
        swap()
    reopened = []
    folder_refresh.refresh_folders(window, [(root, False)], completed=lambda: reopened.append(True))
    _wait(qapp, lambda: window._worker is None)
    qapp.processEvents()
    assert not reopened and root.children == [old]


def test_recheck_cancellation_discards_partial_results(tmp_path):
    path = tmp_path / "image.png"
    _picture(path, 20)
    root = scan(tmp_path).root
    _picture(path, 40)
    stop = threading.Event()

    def cancel(*_):
        stop.set()
        return 40, 10

    readers = MediaReaders(cancel, None)
    before = media_distribution(root, readers, stop)
    plan = before.changed_plan()
    assert refill(root, scan(tmp_path).root) is not None
    assert media_distribution(root, readers, stop, changes=plan) is None
    assert before.entries[0].issue == Issue.CHANGED
