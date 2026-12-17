"""Rename templates, grouping by type and organize templates, on owned temporary files only."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from test_gui import window as window  # noqa: PLC0414

from je_file_tree.core import namespace_moves as moves
from je_file_tree.core.node import Node
from je_file_tree.core.organize_rules import OrganizeRule, OrganizeTemplate, load_template, prepare_organize
from je_file_tree.core.rename_template import RenameTemplate
from je_file_tree.core.scanner import scan
from je_file_tree.core.type_groups import type_group
from je_file_tree.rename_facts import media_facts


def _tree(tmp_path, monkeypatch, names):
    monkeypatch.setattr(moves, "protected_places", lambda: ())
    source, target = tmp_path.resolve() / "source", tmp_path.resolve() / "target"
    source.mkdir()
    target.mkdir()
    stamp = datetime(2026, 3, 4, 5, 6, 7).timestamp()
    for name in names:
        (source / name).write_bytes(b"x" * 10)
        os.utime(source / name, (stamp, stamp))
    return scan(source).root, source, target


def test_template_tokens_padding_dates_parent_and_literal_replacement():
    root = Node("Trip", True, children=[])
    node = Node("IMG_0001 copy.JPG", False, modified=datetime(2026, 3, 4, 5, 6, 7).timestamp(), parent=root)
    template = RenameTemplate("{date}_{time}_{parent}_{n:3}_{stem}{ext}", find=r"\s*copy$", replace="")
    assert template.render(node, 7) == "2026-03-04_050607_Trip_007_IMG_0001.JPG"
    facts = RenameTemplate("{camera}-{width}x{height}{ext}", facts=lambda _node: {"camera": "Cam/X", "width": "40",
                                                                                  "height": "20"})
    assert facts.render(node, 1) == "Cam X-40x20.JPG", "separators in media values become spaces"
    missing = RenameTemplate("{artist}{ext}", facts=lambda _node: {})
    with pytest.raises(ValueError):
        missing.render(node, 1)
    for bad in (("{unknown}",), ("{n:0}",), ("x", "(", ""), ("x", "a", "b/c")):
        with pytest.raises(ValueError):
            RenameTemplate(*bad)


def test_rename_preview_reads_picture_facts_and_moves_nothing(tmp_path, monkeypatch):
    root, source, _target = _tree(tmp_path, monkeypatch, ())
    Image.new("RGB", (40, 20)).save(source / "photo.png")
    root = scan(source).root
    node = root.children[0]
    assert media_facts(node) == {"width": "40", "height": "20"}
    plan = moves.prepare_namespace(root, [node], pattern=RenameTemplate("{width}x{height}-{stem}{ext}",
                                                                        facts=media_facts))
    assert [Path(item.destination).name for item in plan.items] == ["40x20-photo.png"]
    assert sorted(path.name for path in source.iterdir()) == ["photo.png"], "a preview moves nothing"


def test_group_by_type_and_organize_template_first_rule_wins(tmp_path, monkeypatch):
    root, source, target = _tree(tmp_path, monkeypatch, ("a.jpg", "b.mp4", "c.pdf", "setup.exe", "d.zip", "e.xyz"))
    assert {node.name: type_group(node) for node in root.children} == {
        "a.jpg": "images", "b.mp4": "video", "c.pdf": "documents", "setup.exe": "installers", "d.zip": "archives",
        "e.xyz": "other"}
    plan = moves.prepare_namespace(root, root.children, directory=str(target), group_by="type")
    assert {Path(item.destination).parent.name for item in plan.items} == {
        "Pictures", "Videos", "Documents", "Installers", "Archives", "Other"}
    template = OrganizeTemplate("Downloads", (
        OrganizeRule("installers", str(target / "old"), types=("installers",)),
        OrganizeRule("media", str(target), "year", types=("images", "video")),
        OrganizeRule("everything big", str(target / "big"), min_size=1000)))
    (target / "old").mkdir()
    combined = prepare_organize(root, root.children, template)
    destinations = {item.node.name: Path(item.destination).relative_to(target).as_posix() for item in combined.items}
    assert destinations == {"setup.exe": "old/setup.exe", "a.jpg": "2026/a.jpg", "b.mp4": "2026/b.mp4"}
    assert all(item.reason == "" for item in combined.items)
    assert load_template(template.dumps()) == template
    moved = moves.execute_namespace(combined)
    assert len(moved.moved) == 3 and (target / "2026" / "a.jpg").exists() and (source / "c.pdf").exists()


def test_templates_reject_unsafe_rules_and_documents():
    with pytest.raises(ValueError):
        OrganizeRule("x", "relative/path")
    with pytest.raises(ValueError):
        OrganizeRule("x", os.path.abspath("x"), types=("music",))
    with pytest.raises(ValueError):
        OrganizeRule("x", os.path.abspath("x"), extensions=("JPG",))
    document = json.loads(OrganizeTemplate("t", (OrganizeRule("r", os.path.abspath("x")),)).dumps())
    for change in ({"version": 2}, {"extra": 1}, {"rules": [{"name": "r"}]}):
        with pytest.raises(ValueError):
            load_template(json.dumps(document | change))


def test_rename_dialog_previews_find_replace_and_padded_numbers(qapp, window, tmp_path, monkeypatch):
    from je_file_tree.gui.namespace_dialog import NamespaceDialog
    from test_gui import _wait

    root, source, _target = _tree(tmp_path, monkeypatch, ("draft copy.txt",))
    dialog = NamespaceDialog(root, root.children, "auto", window, rename=True)
    try:
        _wait(qapp, lambda: dialog.worker is None or not dialog.worker.isRunning())
        dialog.destination.setText("{n:2}-{stem}{ext}")
        dialog.find.setText(r"\s*copy$")
        dialog._query()
        _wait(qapp, lambda: dialog.plan is not None)
        assert [Path(item.destination).name for item in dialog.plan.items] == ["01-draft.txt"]
        dialog.find.setText("(")
        dialog._query()
        assert dialog.plan is None
        assert sorted(path.name for path in source.iterdir()) == ["draft copy.txt"]
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_number_and_name_tokens_are_distinct_and_parent_is_a_folder_name():
    root = Node("D:\\Photos" if os.name == "nt" else "/data/Photos", True, children=[])
    node = Node("my.png", False, modified=1_700_000_000.0, parent=root)
    root.children.append(node)
    assert RenameTemplate("{n:3}-{name}").render(node, 2) == "002-my.png"
    assert RenameTemplate("{n}-{name}-{stem}{ext}").render(node, 12) == "12-my.png-my.png"
    assert RenameTemplate("{parent}_{name}").render(node, 1) == "Photos_my.png", "not the scan root's whole path"
    drive = Node("D:\\" if os.name == "nt" else "/", True, children=[])
    loose = Node("x.txt", False, parent=drive)
    with pytest.raises(ValueError):
        RenameTemplate("{parent}{ext}").render(loose, 1)


def test_rename_preview_and_apply_use_numbers_and_parent_names(tmp_path, monkeypatch):
    root, source, _target = _tree(tmp_path, monkeypatch, ("a.txt", "b.txt"))
    plan = moves.prepare_namespace(root, root.children, pattern=RenameTemplate("{n:3}-{parent}-{name}"))
    names = sorted(Path(item.destination).name for item in plan.items)
    assert names == ["001-source-a.txt", "002-source-b.txt"] and all(item.reason == "" for item in plan.items)
    assert sorted(path.name for path in source.iterdir()) == ["a.txt", "b.txt"], "the preview moves nothing"
    result = moves.execute_namespace(plan)
    assert len(result.moved) == 2
    assert sorted(path.name for path in source.iterdir()) == names


def test_two_rules_never_claim_the_same_destination_in_one_preview(tmp_path, monkeypatch):
    root, source, target = _tree(tmp_path, monkeypatch, ())
    for folder, name in (("one", "same.jpg"), ("two", "same.mp4"), ("three", "same.jpg")):
        (source / folder).mkdir()
        (source / folder / name).write_bytes(b"x")
    (source / "four").mkdir()
    (source / "four" / "same.jpg").write_bytes(b"y")
    root = scan(source).root
    files = [child for folder in root.children for child in folder.children]
    template = OrganizeTemplate("t", (OrganizeRule("pictures", str(target), types=("images",)),
                                      OrganizeRule("videos", str(target), types=("video",))))
    plan = prepare_organize(root, files, template)
    reasons = sorted((Path(item.destination).name, item.reason) for item in plan.items)
    assert reasons == [("same.jpg", ""), ("same.jpg", "collision"), ("same.jpg", "collision"), ("same.mp4", "")]
    renamed = prepare_organize(root, files, template, collision="rename")
    destinations = [Path(item.destination).name for item in renamed.items]
    assert sorted(destinations) == ["same (2).jpg", "same (3).jpg", "same.jpg", "same.mp4"]
    assert all(item.reason == "" for item in renamed.items)
    moves.execute_namespace(renamed)
    assert sorted(path.name for path in target.iterdir()) == sorted(destinations)


@pytest.mark.parametrize("change", [
    {"version": True}, {"version": "1"}, {"name": 5}, {"name": " "}, {"rules": {}},
    {"rules": [{"name": "r", "directory": "x"}]},
])
def test_template_documents_with_wrong_fields_or_types_are_refused(change):
    document = json.loads(OrganizeTemplate("t", (OrganizeRule("r", os.path.abspath("x")),)).dumps())
    with pytest.raises(ValueError):
        load_template(json.dumps(document | change))


@pytest.mark.parametrize("field, value", [
    ("name", 5), ("directory", "relative"), ("directory", 3), ("group_by", "decade"), ("types", "images"),
    ("types", ["images", "images"]), ("types", [1]), ("extensions", [1]), ("extensions", [".JPG"]),
    ("extensions", ["jpg"]), ("min_size", "1"), ("min_size", True), ("min_size", -1), ("older_days", 1.5),
    ("older_days", 36501),
])
def test_template_rules_with_wrong_values_are_refused(field, value):
    document = json.loads(OrganizeTemplate("t", (OrganizeRule("r", os.path.abspath("x")),)).dumps())
    document["rules"][0][field] = value
    with pytest.raises(ValueError):
        load_template(json.dumps(document))


def _tagged_mp3(**tags: str) -> bytes:
    import struct

    frames = b""
    for name, text in tags.items():
        body = b"\3" + text.encode()
        frames += name.encode() + struct.pack(">I", len(body)) + b"\0\0" + body
    size = len(frames)
    tag = b"ID3\3\0\0" + bytes((size >> 21 & 127, size >> 14 & 127, size >> 7 & 127, size & 127)) + frames
    frame = b"\xff\xfb\x90\x00" + bytes(32)
    return tag + frame + b"Xing" + struct.pack(">II", 1, 100) + bytes(500)


def test_album_artist_and_title_tokens_come_from_the_audio_headers(tmp_path, monkeypatch):
    root, source, _target = _tree(tmp_path, monkeypatch, ())
    (source / "track01.mp3").write_bytes(_tagged_mp3(TIT2="Song", TPE1="Band", TALB="Live/2026"))
    (source / "untagged.mp3").write_bytes(_tagged_mp3(TIT2="Only title"))
    root = scan(source).root
    tagged, untagged = sorted(root.children, key=lambda node: node.name)
    assert media_facts(tagged)["album"] == "Live/2026"
    template = RenameTemplate("{artist} - {album} - {n:2} {title}{ext}", facts=media_facts)
    plan = moves.prepare_namespace(root, [tagged, untagged], pattern=template)
    rows = sorted((Path(item.destination).name if item.destination else "", item.reason) for item in plan.items)
    assert ("Band - Live 2026 - 01 Song.mp3", "") in rows, "a separator inside a tag becomes a space"
    assert any(reason == "error" for _name, reason in rows), "an unknown album is an error, not a made-up name"
