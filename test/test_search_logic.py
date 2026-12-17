"""Boolean search expressions stay consistent across the panel, saved queries and CSV."""

import csv
from datetime import datetime
import threading

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDialogButtonBox, QTableView

from je_file_tree.core.media_distribution import Issue, MediaFile
from je_file_tree.core.node import Node
from je_file_tree.core.search import Query, search
from je_file_tree.core.search_export import export_matches
from je_file_tree.core.search_terms import Observations, TermError, as_expression, dependencies
from je_file_tree.gui.search_builder import SearchBuilder
from je_file_tree.gui.search_panel import SearchPanel
from je_file_tree.gui.tables import LargestFilesModel
from test_gui import _wait


def _root():
    return Node("root", True, children=[
        Node("summer trip.jpg", False, size=50, modified=datetime(2026, 1, 1).timestamp()),
        Node("draft.jpg", False, size=200, modified=datetime(2026, 1, 2, 23, 59, 59).timestamp()),
        Node("take.mp4", False, size=500, modified=datetime(2026, 1, 3).timestamp()),
        Node("rock AND roll.txt", False, size=1000),
    ])


def test_precedence_quotes_and_existing_name_search():
    root = _root()
    a, b, c, d = root.children
    assert search(root, "ext:jpg OR ext:mp4 AND size:>300").matches == [c, b, a]
    assert search(root, "(ext:jpg OR ext:mp4) AND size:>300").matches == [c]
    assert search(root, "ext:jpg NOT name:draft*").matches == [a]
    assert search(root, 'name:"summer trip" or name:"rock AND roll"').matches == [d, a]
    assert search(root, "NOT (ext:mp4 OR ext:txt) size:>=100").matches == [b]
    assert search(root, "rock AND roll").matches == [d]
    assert search(root, "rock AND roll ext:txt").matches == [d]
    assert search(root, Query(text="(ext:jpg OR ext:mp4)", regex=True)).count == 0


def test_calendar_days_and_unknown_evidence_do_not_turn_into_negative_matches():
    root = _root()
    a, b, c, _ = root.children
    assert search(root, "modified:2026-01-02").matches == [b]
    assert search(root, "modified:>=2026-01-02 AND modified:<2026-01-03").matches == [b]
    assert search(root, "NOT modified:<=2026-01-02").matches == [c]
    assert search(root, "modified:>2026-01-01 AND NOT name:take*").matches == [b]
    evidence = Observations(media=[MediaFile(a, (200, 200)), MediaFile(b, (300, 300), issue=Issue.CHANGED)])
    assert search(root, Query("NOT width:>=300", observations=evidence)).matches == [a]
    assert not search(root, "NOT duplicate:true").matches
    assert dependencies("(width:>10 OR duration:>10s) AND NOT (cache:true OR duplicate:true)") == {
        "media", "cleanup", "duplicates"}
    assert not dependencies('name:"fake width:>10"')


@pytest.mark.parametrize("text", ["ext:jpg OR", "ext:jpg AND OR ext:png", "NOT () OR ext:jpg", "(size:>2",
                                  "ext:png OR unknown:x",
                                  "ext:jpg OR )", "name:\"unterminated", "modified:2026-02-29", "size:>1 AND NOT",
                                  "NOT " * 2000 + "ext:jpg", "(" * 1000 + "ext:jpg" + ")" * 1000,
                                  " OR ".join(["ext:jpg"] * 33)])
def test_bad_expression_rejected_without_recursion(text):
    with pytest.raises(TermError):
        search(_root(), text)


def test_panel_save_restore_and_export_compound_filter(qapp, tmp_path):
    panel = SearchPanel(QTableView(), LargestFilesModel())
    panel.set_root(_root())
    try:
        query = "(ext:jpg OR ext:mp4) AND NOT name:draft*"
        panel.box.setText(query)
        panel.rerun()
        _wait(qapp, lambda: not panel.busy)
        panel.save("Review")
        panel.clear_conditions()
        panel._load_saved()
        _wait(qapp, lambda: not panel.busy)
        assert panel.box.text() == query and panel.model.rowCount() == 2
        target = tmp_path / "boolean.csv"
        assert export_matches(panel._result, target, threading.Event()) == 2
        with target.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert sum(int(row["counted_bytes"]) for row in rows) == panel._result.size == 550
        panel.box.setText("ext:jpg OR")
        panel.rerun()
        assert not panel.export_all.isEnabled() and not panel._save_button.isEnabled()
    finally:
        panel.stop(wait=True)
        panel.close()


def test_builder_combines_complete_groups_and_blocks_invalid_values(qapp):
    dialog = SearchBuilder("ext:jpg OR ext:mp4", 500)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    try:
        dialog.field.setCurrentIndex(dialog.field.findData("size"))
        dialog.unit.setCurrentText("B")
        dialog.value.setText("100")
        assert dialog.expression == "(ext:jpg OR ext:mp4) AND size:>=100B"
        dialog.more.click()
        dialog.value.setText("draft*")
        dialog.negate.setChecked(True)
        assert search(_root(), dialog.expression).count == 1
        dialog.more.click()
        dialog.field.setCurrentIndex(dialog.field.findData("modified"))
        dialog.date.setDate(QDate(2026, 1, 3))
        assert dialog.expression.endswith("modified:>=2026-01-03")
        dialog.undo.click()
        assert search(_root(), dialog.expression).count == 2
        dialog.field.setCurrentIndex(dialog.field.findData("ext"))
        dialog.value.setText("txt OR size:>1")
        assert not dialog.expression and not dialog.buttons.button(QDialogButtonBox.Ok).isEnabled()
        dialog.clear.click()
        dialog.value.setText("summer trip")
        assert dialog.expression == 'name:"summer trip"'
    finally:
        dialog.close()


def test_builder_preserves_legacy_name_and_cancel_does_not_change_panel(qapp, monkeypatch):
    panel = SearchPanel(QTableView(), LargestFilesModel())
    panel.set_root(_root())
    panel.box.setText("rock AND roll ext:txt")

    def cancel(dialog):
        assert dialog.expression == 'name:"rock AND roll" AND ext:txt'
        assert search(_root(), dialog.expression).count == 1
        dialog.clear.click()
        return 0

    monkeypatch.setattr(SearchBuilder, "exec", cancel)
    try:
        panel.presets.menu().actions()[0].trigger()
        assert panel.box.text() == "rock AND roll ext:txt"
    finally:
        panel.stop(wait=True)
        panel.close()


def test_preset_filters_entire_group_without_truncation(qapp):
    panel = SearchPanel(QTableView(), LargestFilesModel())
    panel.set_root(_root())
    try:
        panel.box.setText("ext:jpg OR ext:mp4")
        panel._append_term("size:>300")
        assert search(_root(), panel.box.text()).count == 1
        old = panel.box.text()
        panel.box.setMaxLength(len(old) + 3)
        panel._append_term("ext:jpg")
        assert panel.box.text() == old
    finally:
        panel.stop(wait=True)
        panel.close()


def test_accept_builder_with_adjacent_group(qapp, monkeypatch):
    panel = SearchPanel(QTableView(), LargestFilesModel())
    panel.set_root(_root())
    panel.box.setText("ext:jpg OR(ext:mp4)")

    def accept(dialog):
        dialog.value.setText("take")
        dialog.more.click()
        dialog.value.setText("mp4")
        assert dialog.expression.count("(") == 2
        return 1

    monkeypatch.setattr(SearchBuilder, "exec", accept)
    try:
        panel.presets.menu().actions()[0].trigger()
        _wait(qapp, lambda: not panel.busy)
        assert panel.model.rowCount() == 1
    finally:
        panel.stop(wait=True)
        panel.close()


def test_legacy_quotes_cannot_inject_a_boolean_alternative():
    literal = 'x" OR name:"take'
    assert search(_root(), as_expression(literal)).count == 0


def test_builder_respects_utf16_length_limit(qapp):
    dialog = SearchBuilder("", len('name:"📷"'), None)
    try:
        dialog.value.setText("📷")
        assert not dialog.expression
    finally:
        dialog.close()
