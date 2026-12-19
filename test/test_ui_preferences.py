"""Exercise actual hidden Qt dialogs, header persistence, display density and result metrics."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView

from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_review import CleanupReview
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.text_scale import compact_rows
from je_file_tree.gui.ui_preferences import _Columns
from test_gui import _wait, window as window  # noqa: PLC0414


def test_dialog_geometry_columns_and_density(qapp, window, tmp_path):
    (tmp_path / "sample").touch()
    root = scan(tmp_path).root

    def show():
        dialog = CleanupReview(root.children, {}, [], "B", root, window)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.view.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
        dialog.cards.set_mode("details")
        dialog.show()
        qapp.processEvents()
        return dialog

    first = show()
    try:
        # A 250% offscreen display can have fewer than 320 logical pixels per dimension.
        # Choose an on-screen rectangle so Qt need not clamp it during restoreGeometry.
        room = first.screen().availableGeometry()
        first.resize(min(730, room.width() - 48), min(510, room.height() - 48))
        first.view.setColumnWidth(2, 211)
        header = first.view.horizontalHeader()
        controls = header.findChild(_Columns)
        assert controls is not None
        controls._toggle(3, False)
        qapp.processEvents()
        expected = first.size()
    finally:
        first.reject()
        first.shutdown()
    other = show()
    try:
        assert other.size() == expected
        assert other.view.isColumnHidden(3)
        assert abs(other.view.columnWidth(2) - 211) <= 1
        compact_rows(other.view)
        window.density_menu.apply("compact")
        small = other.view.verticalHeader().defaultSectionSize()
        window.density_menu.apply("roomy")
        assert other.view.verticalHeader().defaultSectionSize() > small
    finally:
        window.density_menu.apply("standard")
        other.reject()
        other.shutdown()


def test_dashboard_distinguishes_unknown_duplicates(qapp, window, tmp_path):
    results = window.results
    assert results.metrics.isHidden()
    results.show_outcome(analyse(scan(tmp_path)))
    _wait(qapp, lambda: not results.cleanup.busy)
    assert results.metrics.isHidden(), "the overview cards show these numbers"
    assert "Extra copies —" in results.metrics.text()
    results.begin_scan()
    assert results.metrics.isHidden()


def test_a_column_filter_without_its_state_ignores_the_header_hiding(qapp, window, tmp_path):
    (tmp_path / "sample").touch()
    root = scan(tmp_path).root
    dialog = CleanupReview(root.children, {}, [], "B", root, window)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.cards.set_mode("details")
    dialog.show()
    qapp.processEvents()
    try:
        header = dialog.view.horizontalHeader()
        controls = header.findChild(_Columns)
        del controls.settings  # what a header hiding during its destruction met on Linux
        header.hide()  # the filter sees the Hide event and must not raise
        assert header.isHidden()
    finally:
        dialog.reject()
        dialog.shutdown()
