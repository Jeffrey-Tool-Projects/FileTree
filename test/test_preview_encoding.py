"""Use the same explicit input encodings for the first page of a log and its content search."""

from __future__ import annotations

import codecs
import threading
import zipfile
from pathlib import Path

import pytest

from test_content_encoding import SAMPLES
from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_preview import _node, pane as pane  # noqa: PLC0414
from je_file_tree.core import preview
from je_file_tree.core.content_search import search_contents
from je_file_tree.core.preview import BINARY, TEXT, decode, read_preview
from je_file_tree.gui import i18n, preview_pane


@pytest.mark.parametrize("encoding", SAMPLES)
def test_content_selection_and_preview_can_read_the_same_log(tmp_path, encoding):
    message = SAMPLES[encoding]
    p = tmp_path / "build.log"
    p.write_bytes(message.encode(encoding))
    node = _node(p)
    assert search_contents([node], message, encoding=encoding).files == [node]
    result = read_preview(node, {}, encoding=encoding.upper())
    assert result.kind == TEXT and result.text == message and not result.more
    assert result.signature is None


@pytest.mark.parametrize("encoding", SAMPLES)
@pytest.mark.parametrize(("codec", "mark"), [
    ("utf-8", codecs.BOM_UTF8), ("utf-16le", codecs.BOM_UTF16_LE), ("utf-16be", codecs.BOM_UTF16_BE),
])
def test_the_file_mark_wins_even_when_a_different_encoding_was_selected(tmp_path, encoding, codec, mark):
    p = tmp_path / "source.txt"
    p.write_bytes(mark + "帳號 / 記録 ☆".encode(codec))
    result = read_preview(_node(p), {}, encoding=encoding)
    assert result.signature == codec and result.text == "帳號 / 記録 ☆"


@pytest.mark.parametrize("encoding", SAMPLES)
def test_explicit_encoding_cannot_turn_zero_filled_blocks_into_preview_text(tmp_path, encoding):
    p = tmp_path / "empty.dat"
    p.write_bytes(bytes(4096) + "abc".encode(encoding))
    assert read_preview(_node(p), {}, encoding=encoding).kind == BINARY


def test_unrecognised_preview_encoding_fails_before_open(monkeypatch, tmp_path):
    p = tmp_path / "file.txt"
    p.write_bytes(b"plain")
    node = _node(p)
    monkeypatch.setattr(preview, "opened", lambda *_: pytest.fail("invalid selection opened the input"))
    for bad in ("rot13", "base64", "utf-7", "", None):
        with pytest.raises(ValueError, match="encoding"):
            read_preview(node, {}, encoding=bad)


@pytest.mark.parametrize(("encoding", "sample"), [("cp950", "警告"), ("utf-16be", "舊紀錄"), ("cp949", "실패")])
def test_size_boundary_is_distinct_from_a_dangling_byte_at_eof(tmp_path, monkeypatch, encoding, sample):
    p = tmp_path / "report.txt"
    data = sample.encode(encoding)
    p.write_bytes(data)
    monkeypatch.setattr(preview, "TEXT_BYTES", len(data) - 1)
    result = read_preview(_node(p), {}, encoding=encoding)
    assert result.kind == TEXT and result.more and result.text == sample[:-1]
    assert decode(data[:-1], whole=True, encoding=encoding) is None
    p.write_bytes(data[:-1])
    assert read_preview(_node(p), {}, encoding=encoding).kind == BINARY


def _select(pane, encoding):
    index = pane.encoding.findData(encoding)
    assert index >= 0
    pane.encoding.setCurrentIndex(index)


def _sample(path):
    package = Path(__file__).resolve().parents[1] / "Description" / "Promo" / "FileTree_Build_Check_zh-TW.zip"
    with zipfile.ZipFile(package) as archive:
        for name in ("notes.txt", "CMakeLists.txt"):
            (path / name).write_bytes(archive.read("FileTree-Build-Check/Search/" + name))


def test_details_uses_the_successful_search_for_its_hits_only(qapp, window, tmp_path):
    _sample(tmp_path)
    _scanned(window, qapp, tmp_path)
    results = window.results
    search = results.search
    search.box.setText("ext:txt")
    search.rerun()
    _wait(qapp, lambda: not search.busy)
    panel = search.contents
    _select(panel, "cp950")
    panel.box.setText("警告")
    panel.button.click()
    _wait(qapp, lambda: panel.worker is None)
    (hit,) = search.model.rows()
    assert hit.name == "notes.txt"
    other = next(node for node in results.tree_model.root.iter_files() if node.name == "CMakeLists.txt")
    details = results.details
    details.toggle.setChecked(True)
    previewer = details.preview
    details.set_node(hit)
    assert not previewer.enabled.isChecked() and not previewer._timer.isActive()
    previewer.enabled.setChecked(True)
    _wait(qapp, lambda: previewer._preview is not None)
    assert previewer.encoding.currentData() == "cp950"
    assert "發布前檢查建置警告" in previewer.text.toPlainText()
    assert not previewer.lines.isHidden() and "4" in previewer.lines.label.text()
    marks = previewer.text.extraSelections()
    assert len(marks) == 1 and marks[0].cursor.selectedText() == "警告"
    _select(previewer, "utf-8")
    _wait(qapp, lambda: previewer._preview is not None)
    assert previewer._preview.kind == BINARY and not previewer.text.toPlainText()
    assert panel.encoding.currentData() == "cp950" and search.export_all._result.count == 1
    details.set_node(other)
    _wait(qapp, lambda: previewer._preview is not None)
    assert previewer.encoding.currentData() == "utf-8"
    details.set_node(hit)
    _wait(qapp, lambda: previewer._preview is not None)
    assert previewer.encoding.currentData() == "cp950"
    panel.box.clear()
    assert previewer.lines.isHidden() and not previewer.text.extraSelections()
    details.set_node(None)
    details.set_node(hit)
    _wait(qapp, lambda: previewer._preview is not None)
    assert previewer.encoding.currentData() == "utf-8" and previewer._preview.kind == BINARY


def test_unmarked_preview_switches_are_local_and_survive_retranslation(pane, qapp, tmp_path):
    _sample(tmp_path)
    pane.set_node(_node(tmp_path / "notes.txt"), active=True)
    assert pane.encoding.isHidden()
    pane.enabled.setChecked(True)
    _wait(qapp, lambda: pane._preview is not None)
    assert pane._preview.kind == BINARY and not pane.encoding.isHidden()
    assert pane.encoding.currentData() == "utf-8"
    _select(pane, "cp950")
    _wait(qapp, lambda: pane._preview is not None)
    assert "警告" in pane.text.toPlainText() and pane.text.isReadOnly()
    previous = i18n.current_language()
    try:
        for language in i18n.LANGUAGES:
            i18n.set_language(language)
            pane.retranslate()
            assert pane.encoding.currentData() == "cp950"
            assert pane.encoding.accessibleName() == i18n.tr("preview_encoding")
            assert pane.encoding.toolTip() == i18n.tr("preview_encoding_tip")
            assert pane.encoding.count() == len(SAMPLES)
            assert not pane._timer.isActive()
    finally:
        i18n.set_language(previous)
        pane.retranslate()
    pane.enabled.setChecked(False)
    assert not pane.text.toPlainText() and pane.encoding.isHidden()
    _select(pane, "cp932")
    assert not pane._timer.isActive() and not pane._running


def test_switch_rechecks_snapshot_and_clears_the_old_text(pane, qapp, tmp_path):
    p = tmp_path / "read.txt"
    p.write_bytes(b"initial message")
    pane.set_node(_node(p), active=True)
    pane.enabled.setChecked(True)
    _wait(qapp, lambda: pane._preview is not None)
    p.write_bytes(b"edited")
    _select(pane, "cp950")
    assert not pane.text.toPlainText()
    _wait(qapp, lambda: pane.status.text() == i18n.tr("preview_failed"))
    assert pane.encoding.isHidden() and not pane.text.toPlainText()


def test_late_decoding_cannot_replace_a_newer_encoding(pane, qapp, tmp_path, monkeypatch):
    _sample(tmp_path)
    gate, entered = threading.Event(), threading.Event()
    reader = preview_pane.read_preview

    def slow(*args, **kwargs):
        if kwargs.get("encoding") == "cp950":
            entered.set()
            gate.wait(5)
        return reader(*args, **kwargs)

    monkeypatch.setattr(preview_pane, "read_preview", slow)
    pane.enabled.setChecked(True)
    pane.set_node(_node(tmp_path / "notes.txt"), active=True)
    _wait(qapp, lambda: pane._preview is not None)
    _select(pane, "cp950")
    try:
        _wait(qapp, entered.is_set)
        assert not pane.encoding.isHidden()
        _select(pane, "utf-8")
        _wait(qapp, lambda: pane._preview is not None)
    finally:
        gate.set()
    _wait(qapp, lambda: not pane._running)
    assert pane.encoding.currentData() == "utf-8"
    assert pane._preview.kind == BINARY and not pane.text.toPlainText()


def test_marked_text_and_archives_do_not_offer_unrelated_encoding_options(pane, qapp, tmp_path):
    text = tmp_path / "marked.log"
    text.write_text("已標記", encoding="utf-16")
    files = tmp_path / "files.zip"
    with zipfile.ZipFile(files, "w") as archive:
        archive.writestr("one.txt", "first")
    pane.enabled.setChecked(True)
    for path, expected in ((text, "已標記"), (files, "one.txt")):
        pane.set_node(_node(path), active=True)
        _wait(qapp, lambda: pane._preview is not None)
        assert pane.encoding.isHidden() and expected in pane.text.toPlainText()
