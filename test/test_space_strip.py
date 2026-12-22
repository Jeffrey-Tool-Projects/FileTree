"""The space strip divides a folder honestly and stays usable by pointer, keyboard and screen reader."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
import pytest

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_workspace_gui import workspace as workspace  # noqa: PLC0414 - shared fixture
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.space_parts import MOST_PARTS, part_of, space_parts
from je_file_tree.gui.colours import contrast, tonal_ramp
from je_file_tree.gui.results_view import CONTENTS_TAB, DASHBOARD_TAB
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.space_strip import GAP, SpaceStrip


@pytest.fixture
def folder(tmp_path):
    """Seven folders of falling size, scanned: more than the strip names."""
    for number, size in enumerate((4000, 2000, 1000, 800, 600, 500, 400)):
        (tmp_path / f"part{number}").mkdir()
        (tmp_path / f"part{number}" / "data.bin").write_bytes(b"x" * size)
    return scan(tmp_path).root


def test_parts_are_the_largest_entries_and_one_rest_that_add_up(folder):
    parts = space_parts(folder)
    assert [part.node.name for part in parts[:-1]] == [f"part{number}" for number in range(MOST_PARTS)]
    assert parts[-1].node is None and parts[-1].count == 2 and parts[-1].size == 900
    assert sum(part.size for part in parts) == folder.size
    assert sum(part.share for part in parts) == pytest.approx(1)


def test_a_folder_without_sizes_has_no_parts(tmp_path):
    assert space_parts(None) == () and space_parts(scan(tmp_path).root) == ()


def test_an_entry_belongs_to_the_direct_child_it_lies_in(folder):
    child = next(node for node in folder.children if node.name == "part2")
    assert part_of(folder, child.children[0]) is child and part_of(folder, child) is child
    assert part_of(folder, folder) is None and part_of(None, child) is None


@pytest.mark.parametrize("surface", ["#ffffff", "#1f1f1f", "#000000"])
@pytest.mark.parametrize("accent", ["#ac5a48", "#f38064", "#0067c0", "#4cc2ff"])
def test_ramp_steps_fall_evenly_and_stay_visible(surface, accent):
    ratios = [contrast(tint, QColor(surface)) for tint in tonal_ramp(QColor(accent), QColor(surface), MOST_PARTS)]
    assert ratios == sorted(ratios, reverse=True) and ratios[-1] >= 1.9
    assert all(first > second for first, second in zip(ratios, ratios[1:], strict=False))


def test_boxes_fill_the_strip_in_order_with_a_gap(qapp, folder):
    strip = SpaceStrip(tall=True)
    strip.resize(600, strip.sizeHint().height())
    strip.set_root(folder)
    boxes = strip.boxes()
    assert len(boxes) == len(strip.parts) and boxes[-1].right() <= 600
    assert all(right.left() - left.right() == pytest.approx(GAP) for left, right in zip(boxes, boxes[1:], strict=False))
    assert not strip.grab().isNull()


def test_pointer_and_keyboard_open_the_same_parts(qapp, folder):
    strip = SpaceStrip()
    strip.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    strip.resize(600, strip.sizeHint().height())
    strip.set_root(folder)
    strip.show()
    opened: list[Node] = []
    strip.entry_requested.connect(opened.append)
    middle = strip.boxes()[1].center().toPoint()
    QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=QPoint(middle.x(), middle.y()))
    QTest.keyClick(strip, Qt.Key.Key_Home)
    QTest.keyClick(strip, Qt.Key.Key_Return)
    QTest.keyClick(strip, Qt.Key.Key_End)  # everything else: the folder itself
    QTest.keyClick(strip, Qt.Key.Key_Return)
    assert [node.name for node in opened[:2]] == ["part1", "part0"] and opened[2] is folder
    assert "part0" in strip.accessibleDescription() and strip.accessibleName()
    strip.set_root(None)
    assert strip.isHidden() and strip.boxes() == []


def test_header_strip_marks_the_selection_and_opens_an_entry(window, qapp, sample_tree):
    results = window.results
    outcome = analyse(scan(sample_tree))
    results.show_outcome(outcome)
    strip = results.header.strip
    target = next(part.node for part in strip.parts if part.node is not None)
    results.tabs.setCurrentIndex(DASHBOARD_TAB)
    strip.entry_requested.emit(target)
    _wait(qapp, lambda: results.selected_node() is target)
    assert results.tabs.currentIndex() == CONTENTS_TAB and strip._marked is target


def test_a_lone_tab_shows_no_strip_and_never_holds_the_keyboard(workspace, qapp):
    workspace.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    workspace.show()
    qapp.processEvents()
    assert not workspace.tabs.tabBar().isVisible()
    assert workspace.tabs.focusPolicy() == Qt.FocusPolicy.NoFocus
    first, second = workspace.current, workspace.add_tab()
    qapp.processEvents()
    assert workspace.tabs.tabBar().isVisible() and workspace.tabs.focusPolicy() == Qt.FocusPolicy.TabFocus
    assert second.menuBar().isAncestorOf(workspace.new_button), "the buttons follow the active tab"
    workspace.close_tab(workspace.tabs.indexOf(second))
    _wait(qapp, lambda: workspace.tabs.count() == 1)
    qapp.processEvents()
    assert first.menuBar().isAncestorOf(workspace.new_button) and workspace.new_button.isVisible()


def test_stop_takes_the_place_of_rescan_only_while_a_scan_runs(window, monkeypatch):
    bar, actions = window._toolbar, window._actions
    place = bar.actions().index(actions["rescan"])
    assert actions["stop"] not in bar.actions()
    monkeypatch.setattr(window, "_worker", object())
    window._show_scan_command()
    assert bar.actions()[place] is actions["stop"] and actions["rescan"] not in bar.actions()
    monkeypatch.setattr(window, "_worker", None)
    window._show_scan_command()
    assert bar.actions()[place] is actions["rescan"] and actions["stop"] not in bar.actions()
