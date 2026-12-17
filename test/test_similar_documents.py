"""Similar documents, chained keep rules and the picture overlay."""

from __future__ import annotations

import json
import threading
import zipfile

import pytest
from PySide6.QtGui import QColor, QImage

from je_file_tree.core.duplicates_compare import recommend_chain
from je_file_tree.core.similar_photos import MediaQuality
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.similar_documents import read_text, similar_documents
from je_file_tree.core.similar_photos import PhotoSearchCancelledError
from je_file_tree.gui.image_overlay import compose

_REPORT = " ".join(f"line {number} of the quarterly storage report with figures" for number in range(80))


def _search(root, mode="text", difference=20):
    return similar_documents(root, mode, 1, difference, threading.Event(), lambda _read, _skipped: None)


def test_edited_text_copies_group_and_unrelated_text_stays_apart(tmp_path):
    (tmp_path / "report.txt").write_text(_REPORT, encoding="utf-8")
    (tmp_path / "report (edited).md").write_text(_REPORT.replace("line 3 ", "row 3 "), encoding="utf-8")
    (tmp_path / "other.txt").write_text(" ".join(f"unrelated words {n} apple" for n in range(200)), encoding="utf-8")
    (tmp_path / "binary.txt").write_bytes(b"\0" * 100)
    with zipfile.ZipFile(tmp_path / "report.docx", "w") as package:
        package.writestr("word/document.xml", f"<w:document><w:t>{_REPORT}</w:t></w:document>")
    result = _search(scan(tmp_path).root)
    assert [sorted(node.name for node in group.files) for group in result.groups] == [
        ["report (edited).md", "report.docx", "report.txt"]]
    assert result.groups[0].distances[0] == 0 and max(result.groups[0].distances) <= 20
    assert result.skipped == 1, "binary content under a text suffix is skipped"


def test_structure_mode_groups_one_template_with_different_values(tmp_path):
    for number in range(3):
        document = json.dumps({"id": number, "customer": {"name": f"N{number}", "city": "C"},
                               "items": [{"sku": "S", "qty": number}], "total": 1})
        (tmp_path / f"order{number}.json").write_text(document, encoding="utf-8")
    (tmp_path / "config.json").write_text('{"theme": "dark", "fonts": {"size": 12}, "plugins": []}', encoding="utf-8")
    groups = _search(scan(tmp_path).root, "structure", 10).groups
    assert [sorted(node.name for node in group.files) for group in groups] == [
        ["order0.json", "order1.json", "order2.json"]]


def test_changed_files_hard_links_and_cancel_are_respected(tmp_path):
    first = tmp_path / "a.txt"
    first.write_text(_REPORT, encoding="utf-8")
    root = scan(tmp_path).root
    assert read_text(root.children[0]) is not None
    first.write_text(_REPORT + " more", encoding="utf-8")
    assert read_text(root.children[0]) is None, "a change since the scan"
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(PhotoSearchCancelledError):
        similar_documents(root, "text", 1, 20, cancel, lambda _read, _skipped: None)
    with pytest.raises(ValueError):
        similar_documents(root, "pixels", 1, 20, threading.Event(), lambda _read, _skipped: None)


def test_keep_rules_break_ties_in_order_and_never_pick_between_equals():
    root = Node("owned", True, children=[])
    old_small, old_large, new_large = (Node(name, False, modified=stamp, parent=root)
                                       for name, stamp in (("a", 100.0), ("b", 100.0), ("c", 200.0)))
    quality = {old_small: MediaQuality(width=10, height=10), old_large: MediaQuality(width=40, height=30),
               new_large: MediaQuality(width=40, height=30)}
    nodes = [old_small, old_large, new_large]
    assert recommend_chain(nodes, ["resolution", "oldest"], "", quality) is old_large
    assert recommend_chain(nodes, ["resolution", "newest"], "", quality) is new_large
    assert recommend_chain(nodes, ["resolution"], "", quality) is None, "two equal copies remain"
    assert recommend_chain(nodes, ["metadata", "oldest", "resolution"], "", quality) is old_large


def test_overlay_difference_is_black_for_equal_pictures_and_blend_follows_the_slider(qapp):
    left = QImage(8, 8, QImage.Format.Format_ARGB32)
    left.fill(QColor(200, 100, 50))
    same = compose(left, QImage(left).scaled(16, 16), "difference")
    assert same.pixelColor(3, 3).getRgb()[:3] == (0, 0, 0) and same.size() == left.size()
    right = QImage(8, 8, QImage.Format.Format_ARGB32)
    right.fill(QColor(0, 0, 250))
    assert compose(left, right, "blend", 0).pixelColor(1, 1).getRgb()[:3] == (200, 100, 50)
    assert compose(left, right, "blend", 100).pixelColor(1, 1).getRgb()[:3] == (0, 0, 250)
    assert compose(left, QImage(), "difference").isNull()


def test_duplicates_panel_runs_the_document_search_for_review_only(qapp, tmp_path):
    from je_file_tree.gui.duplicates_panel import DuplicatesPanel
    from test_gui import _wait

    for name in ("plan.txt", "plan-v2.txt"):
        (tmp_path / name).write_text(_REPORT, encoding="utf-8")
    panel = DuplicatesPanel()
    panel.set_root(scan(tmp_path).root)
    try:
        panel.kind.setCurrentIndex(panel.kind.findData("documents"))
        assert panel.distance.value() == 20 and panel.distance.maximum() == 50
        panel.min_size.setCurrentIndex(0)
        panel.start()
        _wait(qapp, lambda: not panel.running)
        group, = panel._photos.groups
        assert sorted(node.name for node in group.files) == ["plan-v2.txt", "plan.txt"]
        assert not panel.groups, "similar documents never become verified duplicate groups"
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


def test_one_thousand_and_one_identical_documents_form_one_group(tmp_path):
    for number in range(1001):
        (tmp_path / f"copy{number:04d}.txt").write_text(_REPORT, encoding="utf-8")
    result = _search(scan(tmp_path).root)
    assert [len(group.files) for group in result.groups] == [1001] and not result.limited
    assert set(result.groups[0].distances) == {0}


def test_large_families_stay_separate_and_linear():
    from je_file_tree.core.similar_documents import _groups, sketch

    root = Node("owned-docs", True, children=[])
    sketches = {}
    for family in range(5):
        words = [f"family{family}word{index}" for index in range(300)]
        for member in range(400):
            edited = list(words)
            edited[member % 300] = f"edit{member}"
            node = Node(f"f{family}-{member}.txt", False, size=1, parent=root)
            sketches[node] = sketch(edited, 4)
    groups, limited = _groups(sketches, 0.8, threading.Event())
    assert sorted(len(group.files) for group in groups) == [400] * 5 and not limited
    assert all(len({node.name.split("-")[0] for node in group.files}) == 1 for group in groups)


def test_a_bucket_needing_too_many_representatives_is_reported_as_limited(monkeypatch):
    from array import array

    from je_file_tree.core import similar_documents as module

    monkeypatch.setattr(module, "_LEADERS", 2)
    root = Node("owned-docs", True, children=[])
    sketches = {}
    for number in range(3):
        values = array("Q", [7, 7, 7, 7] + [number * 1000 + index for index in range(module.SKETCH - 4)])
        sketches[Node(f"d{number}", False, size=1, parent=root)] = values
    groups, limited = module._groups(sketches, 0.9, threading.Event())
    assert groups == [] and limited, "three unlike documents share a band; the third cannot be checked"
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(PhotoSearchCancelledError):
        module._groups(sketches, 0.9, cancel)


def test_damaged_encrypted_and_unsupported_archives_are_skipped_without_stopping(tmp_path):
    (tmp_path / "a.txt").write_text(_REPORT, encoding="utf-8")
    (tmp_path / "b.txt").write_text(_REPORT, encoding="utf-8")
    (tmp_path / "not-a-zip.docx").write_bytes(b"PK\x03\x04 broken")
    with zipfile.ZipFile(tmp_path / "missing-part.docx", "w") as package:
        package.writestr("other.xml", "<x/>")
    with zipfile.ZipFile(tmp_path / "corrupt.docx", "w", compression=zipfile.ZIP_DEFLATED) as package:
        package.writestr("word/document.xml", _REPORT * 3)
    data = bytearray((tmp_path / "corrupt.docx").read_bytes())
    start = data.index(b"word/document.xml") + len("word/document.xml")
    for offset in range(start + 10, start + 60):
        data[offset] ^= 0xFF
    (tmp_path / "corrupt.docx").write_bytes(bytes(data))
    with zipfile.ZipFile(tmp_path / "odd-method.docx", "w") as package:
        package.writestr("word/document.xml", _REPORT)
    data = bytearray((tmp_path / "odd-method.docx").read_bytes())
    for marker in (b"PK\x03\x04", b"PK\x01\x02"):
        at = data.index(marker)
        method = at + (8 if marker == b"PK\x03\x04" else 10)
        data[method:method + 2] = (99).to_bytes(2, "little")  # an unknown compression method
    (tmp_path / "odd-method.docx").write_bytes(bytes(data))
    result = _search(scan(tmp_path).root)
    assert [sorted(node.name for node in group.files) for group in result.groups] == [["a.txt", "b.txt"]]
    assert result.skipped == 4
