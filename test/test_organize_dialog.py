"""The organize editor previews and runs rule templates through the reviewed move flow, on owned files only."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox, QTableWidgetItem

from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core import namespace_moves as moves
from je_file_tree.core.organize_rules import OrganizeRule, OrganizeTemplate
from je_file_tree.core.scanner import scan
from je_file_tree.gui.organize_dialog import OrganizeDialog, TemplateStore, files_to_organize


def _source(tmp_path, monkeypatch):
    monkeypatch.setattr(moves, "protected_places", lambda: ())
    source = tmp_path.resolve() / "Downloads"
    source.mkdir()
    for name in ("photo.jpg", "clip.mp4", "setup.exe", "notes.pdf"):
        (source / name).write_bytes(b"x" * 20)
        os.utime(source / name, (1_700_000_000, 1_700_000_000))
    return source, scan(source).root


def test_saved_templates_round_trip_and_ignore_bad_settings(tmp_path):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    store = TemplateStore(settings)
    template = OrganizeTemplate("Mine", (OrganizeRule("r", os.path.abspath("x"), "type"),))
    store.save(template)
    store.save(OrganizeTemplate("Other", ()))
    assert [saved.name for saved in store.load()] == ["Mine", "Other"] and store.load()[0] == template
    store.remove("Other")
    assert [saved.name for saved in store.load()] == ["Mine"]
    settings.setValue("organize_templates", '[{"version": true}]')
    assert store.load() == []


def test_folders_contribute_their_direct_files(tmp_path):
    (tmp_path / "a" / "deep").mkdir(parents=True)
    (tmp_path / "a" / "one.txt").write_bytes(b"1")
    (tmp_path / "a" / "deep" / "two.txt").write_bytes(b"2")
    root = scan(tmp_path).root
    assert [node.name for node in files_to_organize(root.children)] == ["one.txt"]


def test_editor_previews_applies_and_saves_rules(qapp, window, tmp_path, monkeypatch):
    source, root = _source(tmp_path, monkeypatch)
    target = tmp_path.resolve() / "Sorted"
    target.mkdir()
    window.settings.remove("organize_templates")
    dialog = OrganizeDialog(root, [root], "auto", window, window.settings)
    try:
        editor = dialog.editor
        assert editor.table.rowCount() == 2, "the default template"
        for row in range(2):
            editor.table.setItem(row, 1, QTableWidgetItem(str(target)))
        dialog._query()
        _wait(qapp, lambda: dialog.plan is not None)
        destinations = {item.node.name: Path(item.destination).relative_to(target).as_posix()
                        for item in dialog.plan.items}
        assert destinations == {"photo.jpg": "2023/photo.jpg", "clip.mp4": "2023/clip.mp4",
                                "setup.exe": "Installers/setup.exe", "notes.pdf": "Documents/notes.pdf"}
        assert sorted(path.name for path in source.iterdir()) == ["clip.mp4", "notes.pdf", "photo.jpg", "setup.exe"]
        monkeypatch.setattr(QMessageBox, "exec", lambda _self: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "question", lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes)
        dialog._apply()
        assert not dialog.editor.isEnabled(), "rules are frozen while the batch runs"
        _wait(qapp, lambda: dialog.operation is not None and not dialog.operation.isRunning()
              and (target / "Documents" / "notes.pdf").exists())
        assert (target / "2023" / "photo.jpg").exists() and (target / "Installers" / "setup.exe").exists()
        assert not any(source.iterdir())
        monkeypatch.setattr("je_file_tree.gui.organize_dialog.QInputDialog.getText",
                            lambda *_args, **_kwargs: ("By year and type", True))
        editor.save()
        assert [saved.name for saved in TemplateStore(window.settings).load()] == ["By year and type"]
        editor.table.setItem(0, 5, QTableWidgetItem("many"))
        dialog._query()
        assert dialog.plan is None and "1" in dialog.status.text()
    finally:
        dialog.reject()
        dialog.deleteLater()
