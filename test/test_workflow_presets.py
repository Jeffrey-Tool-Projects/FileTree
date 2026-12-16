"""Schedule presets edit a draft and exported summaries keep coverage and unknown values."""

from dataclasses import replace
import csv
import json

import pytest

from je_file_tree.core.automation import Automation
from je_file_tree.core.background import MonitorConfig, load_config
from je_file_tree.gui.automation_reports import ReportWriter, Summary
from je_file_tree.gui.background_dialog import BackgroundDialog
from je_file_tree.gui.i18n import tr


@pytest.mark.parametrize(("preset", "hours", "priority", "template"), [
    ("general", 24, "normal", "full"), ("gaming", 168, "low", "cleanup"),
    ("developer", 8, "normal", "growth"), ("media", 48, "low", "growth"),
    ("advanced", 2, "high", "full"),
])
@pytest.mark.parametrize("named", [True, False])
def test_apply_only_changes_schedule_fields(qapp, tmp_path, preset, hours, priority, template, named):
    options = Automation("weekly", 120, 3, idle_minutes=5, cpu_limit=70, defer_battery=True)
    original = MonitorConfig(False, name="Test", roots=(str(tmp_path),), automation=options)
    dialog = BackgroundDialog(original, None, named=named)
    try:
        assert not dialog.apply_preset.isEnabled()
        dialog.preset.setCurrentIndex(dialog.preset.findData(preset))
        assert dialog.configuration() == original
        dialog.apply_preset.click()
        assert not dialog.apply_preset.isEnabled()
        expected = replace(original, automation=replace(options, cadence="interval"), interval_hours=hours,
                           priority=priority, report_template=template)
        assert dialog.configuration() == expected
        assert load_config(expected.dumps()) == expected
        assert not dialog.startup.isChecked() and not dialog.mount_alerts.isChecked()
    finally:
        dialog.reject()


def test_report_template_strict_metadata_and_stable_receipts():
    default = MonitorConfig()
    changed = replace(default, report_template="growth")
    assert changed.schedule_id == default.schedule_id
    raw = json.loads(changed.dumps())
    assert raw["version"] == 5
    for bad in (None, [], 1, "other"):
        with pytest.raises(ValueError):
            load_config(json.dumps(dict(raw, report_template=bad)))
    with pytest.raises(ValueError):
        load_config(json.dumps(dict(raw, version=4)))


@pytest.mark.parametrize("template", ["full", "growth", "cleanup"])
def test_export_template_csv_and_html_agree(tmp_path, qapp, template):
    summary = Summary("2026-12-15T09:00:00+00:00", 123, None, True, None, None)
    writer = ReportWriter(tmp_path, "<tag>", str(tmp_path), summary, None, template=template)
    writer.run()
    assert not writer.error
    with next(tmp_path.glob("*.csv")).open(encoding="utf-8-sig", newline="") as stream:
        header, row = csv.reader(stream)
    page = next(tmp_path.glob("*.html")).read_text(encoding="utf-8")
    assert "&lt;tag&gt;" in page and "<tag>" not in page
    assert tr("automation_partial") in row and tr("trend_unknown") in row
    for key, included in (("trend_change", template != "cleanup"), ("automation_count", template != "growth"),
                          ("automation_bytes", template != "growth"), ("history_logical", template != "cleanup")):
        assert (tr(key) in header) == included
        assert (f">{tr(key)}</th>" in page) == included
