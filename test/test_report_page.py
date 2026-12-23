"""The clickable report page keeps names as data, runs only its own script and says what it leaves out."""

import base64
import hashlib
import html
import json
import re
import threading

import pytest

from je_file_tree.core import report_page
from je_file_tree.core.analysis import summarise
from je_file_tree.core.node import Node
from je_file_tree.core.report import ReportCancelledError, prepare_report
from je_file_tree.core.report_page import FILE, FOLDER, LINK, prepare_tree, write_page
from je_file_tree.core.report_page_assets import SCRIPT, STYLE
from je_file_tree.core.scanner import scan
from je_file_tree.gui import i18n
from je_file_tree.report_files import LANGUAGES, console_labels, report_labels

_HOSTILE = ("</script><script>alert(1)</script>", "<!--<script>", "<img src=x onerror=alert(1)>", "{count}",
            "lone\udc80surrogate", "\u2028line")


def _tree(sizes, parent=None, name="/data"):
    """Nested ``{name: size or dict}`` as nodes with totals; no file is read."""
    folder = Node(name, True, children=[], parent=parent)
    for child, value in sizes.items():
        node = _tree(value, folder, child) if isinstance(value, dict) else Node(child, False, size=value, parent=folder)
        folder.children.append(node)
        folder.size += node.size
        folder.file_count += node.file_count if node.is_dir else 1
        folder.dir_count += node.dir_count + 1 if node.is_dir else 0
    return folder


def _page(root, target, language="en", **limits):
    labels = console_labels(language)
    count = write_page(prepare_report(root, summarise(root), labels), prepare_tree(root, **limits), labels, str(target))
    text = target.read_text(encoding="utf-8")
    block = re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S)
    return count, text, json.loads(block[1])


def test_the_largest_entries_of_the_scan_are_taken_with_the_folders_that_lead_to_them():
    root = _tree({"big": {"deep": {"one": 900, "two": 5}, "small": 10}, "mid": {"x": 40, "y": 30}, "tiny": {"z": 1}})
    tree = prepare_tree(root, row_limit=6)
    assert [row[0] for row in tree.rows] == ["/data", "big", "mid", "deep", "x", "one"]
    assert [(tree.rows[item.row][0], item.count, item.rest_count, item.rest_bytes) for item in tree.folders] == [
        ("/data", 2, 1, 1), ("big", 1, 1, 10), ("mid", 1, 1, 30), ("deep", 1, 1, 5)]
    assert tree.total == 10
    for item in tree.folders:  # what is shown and what is left out always add up to the folder
        shown = sum(row[1] for row in tree.rows[item.first:item.first + item.count])
        assert shown + item.rest_bytes == tree.rows[item.row][1]


def test_everything_of_a_small_scan_is_there_and_one_folder_is_bounded(sample_tree):
    root = scan(sample_tree).root
    tree = prepare_tree(root)
    assert len(tree.rows) - 1 == tree.total == root.file_count + root.dir_count
    assert not any(item.rest_count for item in tree.folders)
    crowded = prepare_tree(_tree({f"f{number}": 1 for number in range(50)}), child_limit=20)
    assert (crowded.folders[0].count, crowded.folders[0].rest_count, crowded.folders[0].rest_bytes) == (20, 30, 30)


def test_links_and_unreadable_folders_are_marked_and_links_never_open():
    root = _tree({"kept": {"a": 1}, "link": {"b": 2}})
    root.children[1].is_link = True
    root.children[0].error = "denied"
    rows = {row[0]: row for row in prepare_tree(root).rows}
    assert rows["link"][6] == LINK and rows["kept"][6] == FOLDER and rows["a"][6] == FILE and "b" not in rows
    assert rows["kept"][7] == 1 and rows["link"][7] == 0


def test_a_very_deep_folder_needs_no_recursion():
    root = parent = Node("/data", True, size=1, children=[])
    for _ in range(5000):
        child = Node("d", True, size=1, children=[], parent=parent)
        parent.children.append(child)
        parent = child
    assert len(prepare_tree(root).rows) == 5001


def test_names_stay_data_and_only_the_pages_own_script_and_style_are_allowed(tmp_path):
    root = _tree({name: {name: 10 - number} for number, name in enumerate(_HOSTILE)})
    count, text, data = _page(root, tmp_path / "頁面.html")
    assert count == 2 * len(_HOSTILE)
    assert {row[0] for row in data["rows"]} == {"/data", *_HOSTILE}  # exact names, a lone surrogate included
    scripts = re.findall(r"<script[^>]*>", text)
    assert scripts == ['<script type="application/json" id="data">', "<script>"]  # no name added another
    assert "<img" not in text and "<!--" not in text
    policy = html.unescape(re.search(r'Content-Security-Policy" content="([^"]*)"', text)[1])
    for name, content in (("script-src", SCRIPT), ("style-src", STYLE)):
        digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
        assert f"{name} 'sha256-{digest}';" in policy
        assert f">{content}</" in text
    assert "default-src 'none'" in policy and "unsafe" not in policy
    assert "http://" not in text and "https://" not in text


def test_a_partial_scan_says_so_above_the_list(tmp_path):
    root, labels = _tree({"a": {"b": 1}}), console_labels("en")
    texts = {}
    for partial in (False, True):
        write_page(prepare_report(root, summarise(root), labels, partial=partial), prepare_tree(root), labels,
                   str(tmp_path / "page.html"))
        texts[partial] = (tmp_path / "page.html").read_text(encoding="utf-8")
    assert "<strong>Coverage: Incomplete</strong>" in texts[True] and "<strong>" not in texts[False]


def test_the_script_only_ever_writes_text():
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "Function(", "fetch(",
                 "XMLHttpRequest", "localStorage", "import("):
        assert sink not in SCRIPT
    assert "</" not in SCRIPT and "</" not in STYLE


@pytest.mark.parametrize("language", LANGUAGES)
def test_window_and_console_use_the_same_texts_in_every_language(language, tmp_path):
    before = i18n.current_language()
    try:
        i18n.set_language(language)
        assert report_labels(language, i18n.tr) == console_labels(language)
    finally:
        i18n.set_language(before)
    _count, text, data = _page(_tree({"a": {"b": 1}}), tmp_path / "page.html", language)
    assert f'<html lang="{language}">' in text
    assert all(re.search(r"\blabels\." + key + r"\b", SCRIPT) for key in data["labels"])
    assert set(re.findall(r"\blabels\.(\w+)", SCRIPT)) == set(data["labels"])


def test_the_offered_languages_are_the_windows():
    assert set(LANGUAGES) == set(i18n.LANGUAGES)


def test_stopping_leaves_the_previous_page_and_no_temporary_file(tmp_path, monkeypatch):
    root = _tree({"a": {"b": 1}})
    target = tmp_path / "page.html"
    target.write_text("previous", encoding="utf-8")
    labels, stop = console_labels("en"), threading.Event()
    report, tree = prepare_report(root, summarise(root), labels), prepare_tree(root)
    original = report_page._write_data
    def stopping(*args):
        original(*args)
        stop.set()
    monkeypatch.setattr(report_page, "_write_data", stopping)
    with pytest.raises(ReportCancelledError):
        write_page(report, tree, labels, str(target), cancel=stop)
    with pytest.raises(ReportCancelledError):
        prepare_tree(root, cancel=stop)
    assert target.read_text(encoding="utf-8") == "previous"
    assert [path.name for path in tmp_path.iterdir()] == ["page.html"]
