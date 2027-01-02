"""A page fills its window while it fits, and scrolls instead of stretching the window when it does not."""

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from test_gui import window as window  # noqa: PLC0414 - explicit pytest fixture re-export
from je_file_tree.core.scanner import scan
from je_file_tree.gui.window_settings import RESULTS_PAGE
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.scrolling_page import ScrollingPage


def _settle(qapp) -> None:
    for _ in range(5):  # a shown or hidden scroll bar asks for one more layout
        qapp.processEvents()


@pytest.fixture
def page(qapp):
    content = QWidget()
    layout = QVBoxLayout(content)
    label = QLabel("wrapping words " * 200)
    label.setWordWrap(True)  # its preferred height is far above the minimum
    label.setMinimumSize(100, 60)
    layout.addWidget(label)
    area = ScrollingPage(content)
    area.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    yield area, label
    area.deleteLater()


def test_a_page_that_fits_fills_the_window_without_scroll_bars(page, qapp):
    area, _label = page
    area.resize(400, 300)
    area.show()
    _settle(qapp)
    assert area.widget().size() == area.viewport().size() == QSize(400, 300)
    assert not area.verticalScrollBar().isVisible()


def test_a_page_below_its_minimum_scrolls_and_follows_a_changed_minimum(page, qapp):
    area, label = page
    area.resize(400, 300)
    area.show()
    label.setMinimumHeight(900)
    _settle(qapp)
    assert area.height() == 300 and area.widget().height() >= 900
    assert area.verticalScrollBar().isVisible() and not area.horizontalScrollBar().isVisible()
    label.setMinimumHeight(60)
    _settle(qapp)
    assert area.widget().size() == area.viewport().size() == QSize(400, 300)


def test_results_never_stretch_a_small_window(window, qapp, sample_tree):
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    window.results.show_outcome(analyse(scan(sample_tree)))
    window.pages.setCurrentIndex(RESULTS_PAGE)
    window.show()
    window.resize(1000, 500)
    _settle(qapp)
    assert window.size() == QSize(1000, 500)
    assert window.results.height() >= window.results.minimumSizeHint().height()


def test_tab_into_another_scroll_area_reveals_the_target(page, qapp):
    outer, label = page
    label.hide()
    first = QPushButton("First")
    inner = QScrollArea()
    inner.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    body = QWidget()
    target = QPushButton("Hidden below the fold", body)
    target.move(0, 600)
    body.resize(300, 800)
    inner.setWidget(body)
    outer.widget().layout().addWidget(first)
    outer.widget().layout().addWidget(inner)
    outer.resize(440, 300)
    outer.show()
    QWidget.setTabOrder(first, target)
    first.setFocus()
    _settle(qapp)
    inner.verticalScrollBar().setValue(0)
    assert target.mapTo(inner.viewport(), target.rect().topLeft()).y() > inner.viewport().height()
    QTest.keyClick(first, Qt.Key.Key_Tab)
    _settle(qapp)
    assert outer.focusWidget() is target
    assert inner.viewport().rect().contains(target.mapTo(inner.viewport(), target.rect().center()))


@pytest.mark.parametrize("resize", ["viewport", "content"])
def test_focused_button_stays_in_view_after_resize_but_allows_manual_scrolling(qapp, resize):
    content = QWidget()
    content.setMinimumSize(380, 720)
    target = QPushButton("Details", content)
    target.setGeometry(24, 220, 140, 40)
    area = ScrollingPage(content)
    area.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    area.resize(520, 330)
    area.show()
    target.setFocus()
    _settle(qapp)
    try:
        assert target.visibleRegion().boundingRect() == target.rect()
        if resize == "viewport":
            area.resize(520, 160)
        else:
            target.move(24, 460)
            content.setMinimumHeight(900)
        _settle(qapp)
        assert area.focusWidget() is target and area.verticalScrollBar().value() > 0
        assert target.visibleRegion().boundingRect() == target.rect()
        area.verticalScrollBar().setValue(0)
        _settle(qapp)
        assert area.verticalScrollBar().value() == 0 and target.visibleRegion().isEmpty()
    finally:
        area.close()
        area.deleteLater()
