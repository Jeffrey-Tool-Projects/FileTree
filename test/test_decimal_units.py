"""1,000 or 1,024 bytes per KB: a display choice that every view follows and the window remembers."""

import pytest
from PySide6.QtCore import QSettings

from test_gui import window as window  # noqa: PLC0414
from je_file_tree.core import formatting
from je_file_tree.core.formatting import BINARY, DECIMAL, format_size, set_size_base, size_base
from je_file_tree.core.scanner import scan
from je_file_tree.gui.app import create_window
from je_file_tree.gui.main_window import DECIMAL_UNITS_KEY
from je_file_tree.gui.scan_worker import analyse


@pytest.fixture(autouse=True)
def _binary_afterwards():
    yield
    set_size_base(BINARY)


def test_decimal_base_counts_a_thousand_per_unit():
    assert format_size(1_500_000) == "1.4 MB"
    set_size_base(DECIMAL)
    assert size_base() == DECIMAL
    assert format_size(1_500_000) == "1.5 MB"
    assert format_size(999) == "999 B"
    assert format_size(2_000_000_000_000, "GB") == "2,000.0 GB"
    set_size_base(BINARY)
    assert format_size(1024) == "1.0 KB"
    with pytest.raises(ValueError, match="size base"):
        set_size_base(1023)
    assert formatting.size_base() == BINARY


def test_the_window_switches_redraws_and_remembers(window, qapp, sample_tree, tmp_path):
    window.results.show_outcome(analyse(scan(sample_tree)))
    seen = []
    window.size_unit_changed.connect(seen.append)
    action = window._actions["decimal_units"]
    assert action.isCheckable() and not action.isChecked()
    action.trigger()
    assert size_base() == DECIMAL and seen == [window.size_unit]
    assert window.settings.value(DECIMAL_UNITS_KEY) in (True, "true")
    action.trigger()
    assert size_base() == BINARY
    settings = QSettings(str(tmp_path / "again.ini"), QSettings.Format.IniFormat)
    settings.setValue(DECIMAL_UNITS_KEY, True)
    again = create_window(settings)
    try:
        assert again._actions["decimal_units"].isChecked() and size_base() == DECIMAL
    finally:
        again.close()


def test_imported_settings_apply_the_choice(window):
    from je_file_tree.gui.settings_dialog import apply_settings
    apply_settings(window, {"decimal_units": True})
    assert size_base() == DECIMAL and window._actions["decimal_units"].isChecked()
