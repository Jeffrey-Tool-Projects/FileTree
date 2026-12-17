"""Remember only successful built-in rule hits and keep them out of exported policy files."""

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog

from je_file_tree.core.cleanup import DETAILS
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.formatting import format_time
from je_file_tree.core.scanner import scan
from je_file_tree.gui.app import create_window
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog
from test_cleanup import age_tree
from test_gui import _wait


def _publish(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    source = tmp_path / "source"
    source.mkdir()
    (source / "private-name.dmp").write_bytes(b"1")
    age_tree(source)
    root = scan(source).root
    empty = tmp_path / "other"
    empty.mkdir()
    window = create_window(settings)
    key = "cleanup_hits/crash_dumps"
    try:
        panel = window.results.cleanup
        panel.set_root(root, partial=True)
        _wait(qapp, lambda: not panel.busy)
        assert not settings.contains(key)
        panel.set_root(root)
        old = panel._current
        panel.cancel_analysis()
        panel._show(old, [], None)
        assert not settings.contains(key)
        panel.set_root(root)
        _wait(qapp, lambda: not panel.busy)
        stamp = int(settings.value(key))
        assert stamp > 0
        panel.set_root(scan(empty).root)
        _wait(qapp, lambda: not panel.busy)
        assert int(settings.value(key)) == stamp
    finally:
        window.close()
        window.deleteLater()
    return settings, key, stamp, root


def test_published_hit_survives_empty_scan_and_restart_but_preview_does_not_write(qapp, tmp_path, monkeypatch):
    settings, key, stamp, root = _publish(qapp, tmp_path)
    settings.setValue("cleanup_hits/browser_cache", "invalid")
    settings.sync()
    window = create_window(QSettings(settings.fileName(), QSettings.Format.IniFormat))

    def inspect(dialog):
        row = list(DETAILS).index("crash_dumps")
        assert dialog.table.item(row, 6).text() == format_time(stamp)
        assert dialog.table.isColumnHidden(4) and dialog.table.isColumnHidden(5)
        assert dialog.table.item(list(DETAILS).index("browser_cache"), 6).text() == "—"
        assert str(stamp) not in dialog.policy().dumps()
        assert "2026.12.16" in dialog.version.text()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(CleanupPolicyDialog, "exec", inspect)
    try:
        window.edit_cleanup_policy()
        settings.setValue(key, 1600000000)
        preview = CleanupPolicyDialog(CleanupPolicy(), root, "B", window)
        preview.preview()
        _wait(qapp, lambda: preview._previewed is not None)
        assert not preview.table.isColumnHidden(4) and not preview.table.isColumnHidden(5)
        assert int(settings.value(key)) == 1600000000
        preview.shutdown()
        preview.deleteLater()
    finally:
        window.close()
        window.deleteLater()


def test_only_builtin_keys_survive_corruption_and_out_of_order_results(tmp_path):
    from je_file_tree.gui.cleanup_hits import last_hit, record_hits

    settings = QSettings(str(tmp_path / "hits.ini"), QSettings.Format.IniFormat)
    for bad in ("9" * 5000, "tomorrow", -2, "99999999999", True, ["1"]):
        settings.setValue("cleanup_hits/temp", bad)
        assert not last_hit(settings, "temp")
    record_hits(settings, ("temp", "custom:private", "path/name"), 1700000000)
    record_hits(settings, ("temp",), 1600000000)
    assert settings.allKeys() == ["cleanup_hits/temp"]
    assert last_hit(settings, "temp") == 1700000000
