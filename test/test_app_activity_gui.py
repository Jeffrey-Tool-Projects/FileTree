"""User-initiated activity checks stay separate from proposal selection and review estimates."""

import threading

from PySide6.QtCore import Qt
import pytest

from je_file_tree.core.cleanup import CleanupGroup, DETAILS
from je_file_tree.core.node import Node
from je_file_tree.gui import activity_row, i18n
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.cleanup_review import CleanupReview
from test_gui import _wait


def _tree(tmp_path):
    root = Node(str(tmp_path), True, children=[])
    for app in ("Discord", "Slack"):
        folder = Node(app, True, parent=root, children=[])
        root.children.append(folder)
        folder.children.append(Node("GPUCache", True, parent=folder))
    return root, [folder.children[0] for folder in root.children]


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_check_is_explicit_and_follows_current_row_without_changing_checks(qapp, tmp_path, monkeypatch, language):
    root, nodes = _tree(tmp_path)
    replies = iter([frozenset({"Discord"}), frozenset({"Slack"}), None])
    threads = []

    def sample(_cancel):
        threads.append(threading.get_ident())
        return next(replies)

    monkeypatch.setattr(activity_row, "running_apps", sample)
    original = i18n.current_language()
    i18n.set_language(language)
    dialog = CleanupReview(nodes, dict.fromkeys(nodes, "app_caches"), [], "B", root, precheck=False)
    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        qapp.processEvents()
        row = dialog.activity
        assert not threads and row.button.isEnabled()
        row.button.click()
        _wait(qapp, lambda: row.worker is None)
        assert row.caption.text() == i18n.tr("activity_found", app="Discord", time=row.checked_at)
        assert row.checked_at and threading.get_ident() not in threads
        font = row.font()
        font.setPixelSize(28)
        row.setFont(font)
        dialog.resize(530, 600)
        _wait(qapp, lambda: row.caption.height() >= row.caption.heightForWidth(row.caption.width()))
        assert row.caption.height() >= row.caption.heightForWidth(row.caption.width())
        assert row.rect().contains(row.button.geometry())
        assert row.caption.width() >= row.caption.fontMetrics().horizontalAdvance("Discord")
        dialog.view.setCurrentIndex(dialog.model.index(1, 0))
        assert row.caption.text() == i18n.tr("activity_absent", app="Slack", time=row.checked_at)
        row.button.click()
        _wait(qapp, lambda: row.worker is None)
        assert row.caption.text() == i18n.tr("activity_found", app="Slack", time=row.checked_at)
        row.button.click()
        _wait(qapp, lambda: row.worker is None)
        assert row.caption.text() == i18n.tr("activity_failed")
        assert dialog.selected_nodes() == [] and len(threads) == 3
    finally:
        dialog.shutdown()
        dialog.deleteLater()
        i18n.set_language(original)


def test_gpu_jobs_require_manual_confirmation_and_unknown_apps_hide_check(qapp, tmp_path):
    panel = CleanupPanel()
    row = panel.activity
    node = Node(str(tmp_path / "unrecognized"), True)
    try:
        for key, label in (("cuda_jit", "NVIDIA CUDA"), ("cupy_kernel", "CuPy")):
            row.inspect(node, key)
            assert not row.isHidden() and row.button.isHidden()
            assert row.caption.text() == i18n.tr("activity_unknown", app=label)
        row.inspect(node, "build_output")
        assert row.isHidden() and not row.caption.text()
    finally:
        panel.deleteLater()


def test_panel_reset_cancels_and_discards_late_reply(qapp, tmp_path, monkeypatch):
    root, nodes = _tree(tmp_path)
    started, release = threading.Event(), threading.Event()

    def check(cancel):
        started.set()
        release.wait(5)
        return frozenset({"Discord"})

    monkeypatch.setattr(activity_row, "running_apps", check)
    panel = CleanupPanel()
    panel._root = root
    panel._groups = [CleanupGroup("app_caches", nodes, 0, DETAILS["app_caches"])]
    panel._rebuild()
    try:
        panel.view.setCurrentIndex(panel.model.index(0, 0, panel.model.index(0, 0)))
        row = panel.activity
        row.button.click()
        _wait(qapp, started.is_set)
        worker = row.worker
        assert not row.button.isEnabled()
        panel.set_root(None)
        assert worker.cancel.is_set()
        release.set()
        _wait(qapp, lambda: row.worker is None)
        assert row.isHidden() and not row.checked_at and not row.caption.text()
    finally:
        release.set()
        panel.stop(wait=True)
        panel.deleteLater()


def test_closing_review_waits_for_process_check_without_dispatch(qapp, tmp_path, monkeypatch):
    root, nodes = _tree(tmp_path)
    started, release = threading.Event(), threading.Event()

    def check(cancel):
        started.set()
        release.wait(5)
        return frozenset({"Slack"})

    monkeypatch.setattr(activity_row, "running_apps", check)
    dialog = CleanupReview(nodes, dict.fromkeys(nodes, "app_caches"), [], "B", root)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        dialog.show()
        dialog.activity.button.click()
        _wait(qapp, started.is_set)
        worker = dialog.activity.worker
        dialog.reject()
        assert worker.cancel.is_set() and dialog.isVisible()
        release.set()
        _wait(qapp, lambda: not dialog.isVisible())
        assert not dialog.activity.checked_at
    finally:
        release.set()
        dialog.shutdown()
        dialog.deleteLater()
