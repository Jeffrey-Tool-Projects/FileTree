"""Available memory caps admission, without revoking running work or blocking cancellation."""

import threading
import time

import pytest

from je_file_tree.core import cpu_load, media_readers, memory_load
from je_file_tree.gui import task_scheduler


@pytest.mark.parametrize(("available", "expected"), [(None, 8), (0, 1), (127, 1), (384, 3), (2048, 8)])
def test_memory_limit_does_not_starve_or_exceed_settings(monkeypatch, available, expected):
    monkeypatch.setattr(memory_load, "available_bytes", lambda: None if available is None else available << 20)
    assert memory_load.reader_limit(8) == expected


def test_linux_available_memory_requires_named_field_in_kib(tmp_path, monkeypatch):
    meminfo = tmp_path / "meminfo"
    monkeypatch.setattr(memory_load, "_MEMINFO", meminfo)
    monkeypatch.setattr(memory_load, "sys", type("Linux", (), {"platform": "linux"}))
    assert memory_load.available_bytes() is None
    for entry in ("", "MemAvailable: nope kB", "MemAvailable: -1 kB", "MemAvailable: 4 MB"):
        meminfo.write_text("MemFree: 42 kB\n" + entry)
        assert memory_load.available_bytes() is None
    meminfo.write_text("MemFree: 1 kB\nMemAvailable: 1025 kB\n")
    assert memory_load.available_bytes() == 1025 * 1024


def test_resource_limits_reduce_immediately_and_recover_gradually(monkeypatch):
    available = [256 << 20]
    monkeypatch.setattr(memory_load, "available_bytes", lambda: available[0])
    now = [0.]
    governor = cpu_load.WorkerGovernor(8, times=lambda: None, clock=lambda: now[0])
    assert governor.limit == 2
    assert media_readers.ReaderGovernor(8).limit == 2
    available[0] = 0
    assert governor.update() == 2
    now[0] += cpu_load.SAMPLE_SECONDS
    assert governor.update() == 1
    available[0] = 8192 << 20
    now[0] += cpu_load.SAMPLE_SECONDS
    assert governor.update() == 2


@pytest.mark.parametrize("cancel", [True, False])
def test_inventory_waits_only_while_memory_is_low(monkeypatch, cancel):
    available = [128 << 20]
    monkeypatch.setattr(memory_load, "available_bytes", lambda: available[0])
    queue = task_scheduler.AnalysisQueue(2)
    stop = threading.Event()
    result = []

    def another():
        with queue.slot(stop) as entered:
            result.append(entered)

    with queue.slot(threading.Event()) as first:
        assert first
        worker = threading.Thread(target=another)
        worker.start()
        deadline = time.monotonic() + 2
        while not queue.counts[2] and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(.01)
        assert queue.counts[2] == 1 and not result
        if cancel:
            stop.set()
        else:
            available[0] = 4096 << 20
        worker.join(2)
        assert result == [not cancel]
    assert queue.counts == (0, 2, 0)
