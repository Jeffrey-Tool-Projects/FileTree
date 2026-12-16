"""Low-memory mode limits new scans, whole-tree readers and thumbnail caches, and keeps the user's own choices."""

import threading
import time

import pytest

from je_file_tree.core import low_memory
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui import media_gallery
from je_file_tree.gui.task_scheduler import INVENTORIES, AnalysisQueue
from test_gui import window as window  # noqa: PLC0414 - explicit pytest fixture re-export

pytestmark = pytest.mark.usefixtures("closed_windows_gone")


def test_limit_scan_keeps_what_is_included_and_drops_extra_records():
    chosen = ScanOptions(include_hidden=False, workers=12, exclude=("node_modules",), gentle=True,
                         file_times=True, windows_owners=True, exact_windows_allocation=True,
                         count_hard_links=True, mft=True)
    limited = low_memory.limit_scan(chosen)
    assert limited.workers == low_memory.SCAN_WORKERS and limited.adaptive
    assert not (limited.file_times or limited.windows_owners or limited.mft)
    assert (limited.include_hidden, limited.exclude, limited.gentle, limited.exact_windows_allocation,
            limited.count_hard_links) == (False, ("node_modules",), True, True, True)
    assert low_memory.limit_scan(ScanOptions(workers=1)).workers == 1


def test_low_memory_scan_still_records_identity_snapshots(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.txt").write_bytes(b"abc")
    root = scan(tmp_path, options=low_memory.limit_scan(ScanOptions(file_times=True))).root
    entry = root.children[0].children[0]
    assert entry.snapshot is not None and len(entry.snapshot) == len(root.children[0].snapshot)


def test_resizing_the_queue_admits_one_reader_until_the_first_ends():
    queue = AnalysisQueue(2)
    queue.resize(1)
    first, second = threading.Event(), threading.Event()
    release = threading.Event()
    order = []

    def reader(name, admitted):
        with queue.slot(threading.Event()) as granted:
            order.append((name, granted))
            admitted.set()
            release.wait(5)

    one = threading.Thread(target=reader, args=("one", first))
    one.start()
    assert first.wait(5)
    two = threading.Thread(target=reader, args=("two", second))
    two.start()
    time.sleep(0.3)
    assert not second.is_set() and queue.counts[:2] == (1, 1)
    release.set()
    assert second.wait(5)
    one.join(5)
    two.join(5)
    assert order == [("one", True), ("two", True)] and queue.counts == (0, 1, 0)
    queue.resize(2)
    assert queue.counts == (0, 2, 0)
    with pytest.raises(ValueError):
        queue.resize(0)


def test_shrinking_below_running_readers_waits_for_them():
    queue = AnalysisQueue(2)
    release = threading.Event()
    entered = threading.Barrier(3)

    def reader():
        with queue.slot(threading.Event()):
            entered.wait(5)
            release.wait(5)

    threads = [threading.Thread(target=reader) for _ in range(2)]
    for thread in threads:
        thread.start()
    entered.wait(5)
    queue.resize(1)
    assert queue.counts == (2, 1, 0), "running readers keep their slots"
    late = threading.Event()

    def third():
        with queue.slot(threading.Event()):
            late.set()

    waiter = threading.Thread(target=third)
    waiter.start()
    time.sleep(0.3)
    assert not late.is_set()
    release.set()
    assert late.wait(5)
    for thread in (*threads, waiter):
        thread.join(5)
    assert queue.counts == (0, 1, 0)


@pytest.fixture
def restore_limits():
    yield
    INVENTORIES.resize(low_memory.INVENTORY_SLOTS_NORMAL)
    media_gallery.set_icon_budget(low_memory.ICON_BYTES_NORMAL)


def test_window_switch_limits_new_scans_and_keeps_chosen_options(window, restore_limits):
    window._actions["capture_file_times"].setChecked(True)
    window.set_workers(8)
    window._actions["low_memory"].trigger()
    assert window._actions["low_memory"].isChecked() and window.settings.value("low_memory", type=bool)
    limited, chosen = window._scan_options(), window.chosen_scan_options()
    assert (limited.workers, limited.file_times) == (low_memory.SCAN_WORKERS, False)
    assert (chosen.workers, chosen.file_times) == (8, True), "presets, restarts and exports keep these"
    assert INVENTORIES.counts[1] == low_memory.INVENTORY_SLOTS
    assert media_gallery.icon_budget() == low_memory.ICON_BYTES
    window._actions["low_memory"].trigger()
    assert not window.settings.value("low_memory", type=bool)
    assert window._scan_options() == chosen
    assert INVENTORIES.counts[1] == low_memory.INVENTORY_SLOTS_NORMAL
    assert media_gallery.icon_budget() == low_memory.ICON_BYTES_NORMAL


def test_settings_file_applies_low_memory_at_once(window, restore_limits):
    from je_file_tree.gui.settings_dialog import apply_settings

    apply_settings(window, {"low_memory": True})
    assert window._actions["low_memory"].isChecked() and INVENTORIES.counts[1] == 1
    apply_settings(window, {"low_memory": False})
    assert not window._actions["low_memory"].isChecked() and INVENTORIES.counts[1] == 2
