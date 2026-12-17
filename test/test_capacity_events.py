"""Capacity events: daily increments, fast growth with causes, temp anomalies, surges and history retention."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest

from je_file_tree.core.capacity_events import (
    daily_increments, fast_growth, infer_cause, surge_after_cleanup, temp_anomalies,
)
from je_file_tree.core.history import ScanHistory
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import ScanOptions, scan

GIB = 1 << 30


def test_daily_increments_use_each_days_last_scan():
    day = datetime(2026, 12, 1, 12, tzinfo=UTC)
    observations = [(day, 100), (day + timedelta(hours=2), 150), (day + timedelta(days=1), 120),
                    (day + timedelta(days=3), 220)]
    changes = daily_increments(observations)
    assert [(row.change, row.scans) for row in changes] == [(-30, 1), (100, 1)]
    assert daily_increments([(day, 1)]) == []


def test_fast_growth_thresholds_watched_folders_and_cause_evidence():
    changes = [("C:/Users/a/Downloads", 1 * GIB, 3 * GIB), ("C:/Users/a/Videos/OBS", None, 2 * GIB),
               ("C:/Users/a/Big", 100 * GIB, 101 * GIB + 1), ("C:/Users/a/Projects", 10, 20),
               ("C:/Users/a/gone", 5, None)]
    found = fast_growth(changes, watched=["C:/Users/a/Projects"])
    assert [(row.folder, row.cause.kind) for row in found] == [
        ("C:/Users/a/Downloads", "downloads"), ("C:/Users/a/Videos/OBS", "recordings"),
        ("C:/Users/a/Projects", "unknown")]
    assert found[1].change == 2 * GIB and found[1].cause.evidence == "obs"
    assert infer_cause("D:/Fresh", None).kind == "new_folder"
    assert infer_cause("C:/x/AppData/Local/Google/Chrome/User Data/Default/Cache", 1).kind == "caches"


def test_temp_anomalies_report_large_temp_folders_only():
    root = Node("C:/Users/a", True, size=10 * GIB, children=[])
    appdata = Node("AppData", True, parent=root, size=3 * GIB, children=[])
    local = Node("Local", True, parent=appdata, size=3 * GIB, children=[])
    temp = Node("Temp", True, parent=local, size=3 * GIB, children=[])
    other = Node("Documents", True, parent=root, size=GIB, children=[])
    root.children.extend((appdata, other))
    appdata.children.append(local)
    local.children.append(temp)
    found = temp_anomalies(root)
    assert [row.path.replace("\\", "/") for row in found] == ["C:/Users/a/AppData/Local/Temp"]
    assert found[0].share == pytest.approx(0.3)
    assert temp_anomalies(root, minimum=4 * GIB, share=0.5) == []


def test_surge_after_cleanup_measures_regrowth_within_the_window():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    observations = [(start, 100 * GIB), (start + timedelta(days=2), 98 * GIB),
                    (start + timedelta(days=30), 200 * GIB)]
    surges = surge_after_cleanup([(start + timedelta(hours=1), 4 * GIB)], observations)
    assert len(surges) == 1 and surges[0].regrown == 2 * GIB, "96 GiB after the clean-up, 98 GiB two days later"
    assert surge_after_cleanup([(start + timedelta(hours=1), 3 * GIB)], observations) == [], "1 of 3 GiB came back"
    assert surge_after_cleanup([(start - timedelta(days=1), GIB)], observations) == [], "no scan before it"


def test_history_age_retention_keeps_each_roots_newest_scan(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "file").write_bytes(b"x")
    store = ScanHistory(tmp_path / "history", max_days=30)
    root = scan(source).root
    first = store.save(root)
    second = store.save(root)
    for entry, days in ((first, 60), (second, 45)):
        text = entry.path.read_text(encoding="utf-8")
        old = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="microseconds")
        entry.path.write_text(text.replace(entry.saved, old, 1), encoding="utf-8")
    third = store.save(root)
    remaining = sorted(path.name for path in third.path.parent.iterdir())
    assert remaining == [third.path.name], "both expired scans go once a newer one exists"
    lone = ScanHistory(tmp_path / "lone", max_days=1)
    kept = lone.save(root)
    old = (datetime.now(UTC) - timedelta(days=9)).isoformat(timespec="microseconds")
    kept.path.write_text(kept.path.read_text(encoding="utf-8").replace(kept.saved, old, 1), encoding="utf-8")
    lone._retain(tmp_path / "unrelated", None)
    assert kept.path.exists(), "a root's newest scan stays even when it is old"
    with pytest.raises(ValueError):
        ScanHistory(tmp_path / "x", max_days=-1)
    assert os.path.isdir(tmp_path / "history")


def test_history_text_names_the_growing_subfolder_and_its_likely_cause(tmp_path):
    from je_file_tree.core.trends import TrendQuery, query_trend
    from je_file_tree.gui.history import capacity_text

    source = tmp_path / "source"
    downloads = source / "data" / "Downloads"
    downloads.mkdir(parents=True)
    (downloads / "a.bin").write_bytes(b"x" * 10)
    store = ScanHistory(tmp_path / "history")
    store.save(scan(source).root, options=ScanOptions())
    (downloads / "b.bin").write_bytes(b"x" * 5000)
    store.save(scan(source).root, options=ScanOptions())
    trend = query_trend(store, TrendQuery(str(source), "data"))
    text = capacity_text(trend, "B")
    assert "Downloads grew +5,000 B" in text.replace("\\", "/").split("/")[-1] or "+5,000 B" in text
    assert "Downloads" in text and "(name “downloads”)" in text


def test_findings_combine_temp_folders_and_regrowth_from_journal_batches():
    from je_file_tree.core.capacity_events import cleanup_batches, findings
    from je_file_tree.core.operation_journal import OperationOutcome, OperationRecord

    def record(batch, stamp, status, size):
        return OperationRecord(f"{batch}{stamp}", batch, stamp, "C:/x", None, "manual", OperationOutcome(status),
                               logical=size)

    records = [record("a", "2026-12-01T01:00:00+00:00", "moved", 3 * GIB),
               record("a", "2026-12-01T01:05:00+00:00", "moved", GIB),
               record("a", "2026-12-01T01:06:00+00:00", "failed", 9 * GIB),
               record("b", "2026-12-20T00:00:00+00:00", "approved", GIB)]
    assert cleanup_batches(records) == [(datetime(2026, 12, 1, 1, 5, tzinfo=UTC), 4 * GIB)]
    root = Node("C:/Users/a", True, size=10 * GIB, children=[])
    temp = Node("Temp", True, size=3 * GIB, children=[])
    local = Node("Local", True, size=3 * GIB, children=[temp])
    appdata = Node("AppData", True, size=3 * GIB, children=[local], parent=root)
    local.parent, temp.parent = appdata, local
    root.children.append(appdata)
    start = datetime(2026, 12, 1, tzinfo=UTC)
    observations = [(start, 100 * GIB), (start + timedelta(days=2), 98 * GIB)]
    found = findings(root, observations, cleanup_batches(records))
    assert [(item.kind, item.size) for item in found] == [("temp", 3 * GIB), ("surge", 2 * GIB)]
    assert len({item.key for item in found}) == 2
