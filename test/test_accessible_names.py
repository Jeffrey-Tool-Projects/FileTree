"""Every input of the results window has a name a screen reader can say (UI plan #311)."""

from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLabel, QLineEdit, QSlider

from je_file_tree.core.scanner import scan
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.window_settings import RESULTS_PAGE

from test_gui import window as window  # noqa: PLC0414 - shared fixture

INPUTS = (QLineEdit, QComboBox, QAbstractSpinBox, QSlider)


def _unnamed(root):
    buddies = {label.buddy() for label in root.findChildren(QLabel) if label.buddy() is not None}
    found = []
    for kind in INPUTS:
        for widget in root.findChildren(kind):
            if isinstance(widget.parent(), (QComboBox, QAbstractSpinBox)):
                continue  # the line edit inside a combo or spin box speaks for its owner
            if not widget.accessibleName() and widget not in buddies:
                found.append(f"{type(widget).__name__} in {type(widget.parentWidget()).__name__}")
    return found


def test_every_input_on_every_results_page_is_named(window, qapp, sample_tree):
    results = window.results
    results.show_outcome(analyse(scan(sample_tree)))
    window.pages.setCurrentIndex(RESULTS_PAGE)
    for index in range(results.tabs.count()):
        results.tabs.setCurrentIndex(index)  # lazy pages build their inputs on first show
        qapp.processEvents()
    assert _unnamed(window) == []
