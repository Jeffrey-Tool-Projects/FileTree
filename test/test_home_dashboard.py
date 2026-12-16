"""Home sections, dated suggestions and growth use snapshots without starting source scans."""

from dataclasses import replace
from datetime import datetime, timedelta, UTC
import json
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDialog

from test_cleanup import age_tree
from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_workspace_gui import workspace as workspace  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.core.background import MonitorConfig
from je_file_tree.core.history import HistoryCancelledError, ScanHistory
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui import home_dashboard, welcome
from je_file_tree.gui.home_dashboard import HomeLayoutDialog, LAYOUT_KEY, SECTIONS, growth_rows, read_layout
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CLEANUP_TAB, SUGGESTIONS_PAGE


def _save(store, source, at, size):
    (source / "file").write_bytes(b"x" * size)
    entry = store.save(scan(source).root, options=ScanOptions())
    body = entry.path.read_text(encoding="utf-8")
    entry.path.write_text(body.replace(entry.saved, at.isoformat(), 1), encoding="utf-8", newline="")
    return replace(entry, saved=at.isoformat())


def test_endpoints_compare_only_the_requested_buckets_and_dates(tmp_path):
    store = ScanHistory(tmp_path / "history")
    sources = [tmp_path / name for name in ("slow", "fast", "other")]
    for source in sources:
        source.mkdir()
    slow, fast, other = sources
    start = datetime(2026, 1, 1, tzinfo=UTC)
    day = timedelta(days=1)
    _save(store, slow, start - day, 99)
    _save(store, slow, start, 1)
    _save(store, slow, start + 4 * day, 101)
    _save(store, slow, start + 5 * day, 500)
    _save(store, fast, start, 10)
    _save(store, fast, start + day, 60)
    _save(store, other, start, 20).path.write_text("broken", encoding="utf-8")
    roots = (str(slow), str(fast))
    bounds = store.endpoints(roots, start=start, end=start + 5 * day)
    rows = growth_rows(bounds)
    assert [(row.root, row.change, row.daily) for row in rows] == [(str(fast), 50, 50), (str(slow), 100, 25)]
    first, last = bounds[str(fast)]
    changed = replace(last.measurement, include_hidden=not last.measurement.include_hidden)
    for newer in (first, replace(last, incomplete=True), replace(last, measurement=None),
                  replace(last, measurement=changed)):
        assert not growth_rows({str(fast): (first, newer)})
    with pytest.raises(ValueError, match="unreadable"):
        store.endpoints((str(other),), start=start, end=start + day)
    with pytest.raises(ValueError, match="period"):
        store.endpoints(roots, start=start, end=start)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(HistoryCancelledError):
        store.endpoints(roots, start=start, end=start + day, cancel=cancel)


def test_dashboard_layout_accept_cancel_and_restore(window, monkeypatch):
    page = window.welcome

    def customize(dialog):
        dialog.rows.item(0).setCheckState(Qt.CheckState.Unchecked)
        dialog.down.click()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(HomeLayoutDialog, "exec", customize)
    page.customize.click()
    assert page.section_order[1] == ("welcome_drives", False)
    assert page.sections["welcome_drives"].isHidden()
    assert page._sections.indexOf(page.sections["welcome_places"]) == 0
    assert read_layout(window.settings) == page.section_order
    monkeypatch.setattr(HomeLayoutDialog, "exec", lambda _dialog: QDialog.DialogCode.Rejected)
    page.customize.click()
    assert page.section_order[1] == ("welcome_drives", False)
    for raw in ("null", "[", json.dumps([["welcome_drives", "yes"]]), json.dumps([["unknown", False]])):
        window.settings.setValue(LAYOUT_KEY, raw)
        assert read_layout(window.settings) == tuple((key, True) for key in SECTIONS)


def test_growth_reads_off_thread_and_never_scans_without_a_click(window, monkeypatch, tmp_path, qapp):
    store = ScanHistory(tmp_path / "history")
    source = tmp_path / "sources"
    source.mkdir()
    now = datetime.now(UTC)
    _save(store, source, now - timedelta(days=10), 50)
    _save(store, source, now, 100)
    calls = []
    original = store.endpoints

    def read(*args, **kwargs):
        calls.append(threading.current_thread())
        return original(*args, **kwargs)

    monkeypatch.setattr(store, "endpoints", read)
    monkeypatch.setattr(home_dashboard, "configured_history", lambda settings: store)
    monkeypatch.setattr(welcome, "drives", lambda: [])
    page = window.welcome
    page.set_recent([str(source)])
    assert not calls
    window.show()
    growth = page.growth
    _wait(qapp, lambda: calls and growth.worker is None)
    assert not growth.rows and growth.message.text() == tr("dash_empty")
    growth.period.setCurrentIndex(1)
    _wait(qapp, lambda: growth.worker is None)
    assert growth.rows[0].change == 50 and all(thread is not threading.current_thread() for thread in calls)
    card = growth.grid.itemAt(0).widget()
    assert str(source) in card.accessibleName()
    assert window._worker is None and window._pending_scan is None
    requested = []
    page.scan_requested.disconnect()
    page.scan_requested.connect(requested.append)
    card.click()
    assert requested == [str(source)]
    growth.period.setCurrentIndex(2)
    growth.start_date.setDate(QDate.currentDate())
    growth.end_date.setDate(QDate.currentDate().addDays(-1))
    _wait(qapp, lambda: growth.worker is None)
    assert growth.message.text() == tr("trend_date_order") and not growth.rows

    class UnsupportedDate(datetime):
        def astimezone(self, tz=None):
            raise OSError("outside local time range")

    monkeypatch.setattr(home_dashboard, "datetime", UnsupportedDate)
    growth.start_date.setDate(QDate(1800, 1, 1))
    assert growth.message.text() == tr("trend_invalid", reason="outside local time range")
    assert growth.worker is None


def test_scheduled_suggestions_use_existing_review_and_skip_expired_reports(window):
    page = window.welcome
    now = time.time()
    baseline = SimpleNamespace(candidate_count=7, candidates=(object(),))
    current = SimpleNamespace(context=SimpleNamespace(prepared_at=now - 1, expires_at=now + 100), baseline=baseline)
    expired = SimpleNamespace(context=SimpleNamespace(prepared_at=now - 10, expires_at=now - 1), baseline=baseline)
    requests = []
    reports = [current, expired]
    page.bind_proposals(lambda: tuple(reports), lambda: requests.append("review"))
    assert page.review.caption == tr("dash_pending", count="7", roots="1")
    page.review.click()
    assert requests == ["review"] and window._worker is None
    reports.clear()
    page._update_proposals()
    assert page.review.caption == tr("dash_wait")


def test_unknown_drive_free_space_is_not_a_full_drive_alert(window):
    page = window.welcome
    page.drive_rows = (welcome.DriveSnapshot("Q:/", "Unknown", 1000, -1),
                       welcome.DriveSnapshot("R:/", "Full", 1000, 25))
    page.retranslate()
    unknown, full = page.drive_cards
    assert unknown.bar.isHidden() and unknown.free.text() == tr("dash_space_unknown")
    assert full.usage.text() == tr("dash_low", percent="97.5 %")


def test_home_review_navigates_to_existing_results_without_choosing_files(workspace, tmp_path, qapp):
    source = tmp_path / "owned"
    (source / "empty").mkdir(parents=True)
    age_tree(source)
    workspace.settings.setValue("history_enabled", False)
    scanned = workspace.current
    scanned.start_scan(str(source))
    blank = workspace.add_tab()
    _wait(qapp, lambda: bool(blank.welcome.review_tiles))
    tile = blank.welcome.review_tiles[0]
    assert tile.title == str(source)
    assert blank.welcome.open_reviews[0].count == 1
    assert not blank.welcome.activity.isHidden()
    assert blank.welcome.activity.text() == tr("home_activity", active="0", reviews="1")
    tile.click()
    assert workspace.current is scanned
    assert scanned.results.tabs.currentIndex() == CLEANUP_TAB
    assert scanned.results.cleanup_pages.currentIndex() == SUGGESTIONS_PAGE
    assert not scanned.results.cleanup._selected()
    assert (source / "empty").is_dir() and not workspace.operations.busy
    workspace.tabs.setCurrentWidget(blank)
    workspace.close_tab(workspace.tabs.indexOf(scanned))
    _wait(qapp, lambda: not blank.welcome.review_tiles)


def test_home_narrow_layout_reflows_cached_drives_without_restarting_discovery(window, qapp, monkeypatch):
    rows = [welcome.DriveSnapshot("Q:/", "Main", 1000, 25), welcome.DriveSnapshot("R:/", "Other", 900, 400)]
    monkeypatch.setattr(welcome.DriveWorker, "run", lambda worker: worker.ready.emit(tuple(rows)))
    page = window.welcome
    window.resize(1140, 800)
    window.show()
    _wait(qapp, lambda: len(page.drive_cards) == 2)
    items = [page._drives.itemAt(i) for i in range(2)]
    buttons = [card.button for card in page.drive_cards]
    assert page._drives.getItemPosition(1)[:2] == (0, 1)
    window.resize(630, 530)
    _wait(qapp, lambda: page._drives.getItemPosition(1)[:2] == (1, 0))
    assert page.scroll.horizontalScrollBar().maximum() == 0
    assert [card.button for card in page.drive_cards] == buttons
    assert all(page._drives.itemAt(i) is item for i, item in enumerate(items))
    window.resize(1140, 800)
    _wait(qapp, lambda: page._drives.getItemPosition(1)[:2] == (0, 1))


def test_local_week_includes_six_previous_midnights_and_today():
    start, end = home_dashboard.local_period(QDate(2026, 12, 14), 7)
    assert start == datetime(2026, 12, 8).astimezone()
    assert end == datetime(2026, 12, 15).astimezone()
    assert (start, end) == home_dashboard.local_period(QDate(2026, 12, 14), 0, QDate(2026, 12, 8))


def test_home_uses_background_free_space_boundary(window):
    window.settings.setValue("background_config", MonitorConfig(threshold=20).dumps())
    page = window.welcome
    page.drive_rows = (welcome.DriveSnapshot("Q:/", "Low", 100, 19),
                       welcome.DriveSnapshot("R:/", "OK", 100, 20))
    page.retranslate()
    assert page.drive_cards[0].usage.text() == tr("dash_low", percent="81.0 %")
    assert page.drive_cards[1].usage.text() == tr("welcome_drive_used", percent="80.0 %")
