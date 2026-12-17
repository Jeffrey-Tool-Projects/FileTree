"""Device hints are descriptive. They never change the path selected for scanning."""

import threading
from types import SimpleNamespace

from test_gui import _wait, window as window  # noqa: PLC0414
from je_file_tree.core import storage_kind
from je_file_tree.gui import welcome


def test_unreadable_device_is_unknown(monkeypatch):
    monkeypatch.setattr(storage_kind, "sys", SimpleNamespace(platform="linux"))
    def denied(_device):
        raise PermissionError
    monkeypatch.setattr(storage_kind, "_linux_device", denied)
    assert storage_kind.storage_kind("/mnt/media", device=101) == "unknown"


def test_windows_network_paths_do_not_query_local_disks(monkeypatch):
    import ntpath
    monkeypatch.setattr(storage_kind, "os", SimpleNamespace(path=ntpath))
    monkeypatch.setattr(storage_kind, "sys", SimpleNamespace(platform="win32"))
    for path in (r"\\server\share", "//server/share", r"\\?\UNC\server\share\logs"):
        assert storage_kind.storage_kind(path) == "network"
    assert storage_kind.storage_kind(r"\\?\Volume{1234}\folder") == "unknown"


def test_local_and_network_media_have_separate_sources(monkeypatch):
    monkeypatch.setattr(storage_kind, "sys", SimpleNamespace(platform="linux"))
    calls = []
    monkeypatch.setattr(storage_kind, "_linux_device", lambda device: calls.append(device) or "ssd")
    assert storage_kind.storage_kind("/mnt/share", filesystem="CIFS") == "network"
    assert storage_kind.storage_kind("/mnt/cloud", filesystem="fuse.sshfs") == "network"
    assert storage_kind.storage_kind("/mnt/disk", device=27) == "ssd"
    assert storage_kind.storage_kind(None) == "unknown"
    assert calls == [27]


def test_home_shows_capacity_before_probe_and_keeps_native_path(window, monkeypatch, qapp):
    page = window.welcome
    started, release = threading.Event(), threading.Event()
    root = "Q:/"
    volume = SimpleNamespace(rootPath=lambda: root, displayName=lambda: "Cart",
                             bytesTotal=lambda: 1000, bytesAvailable=lambda: 400, fileSystemType=lambda: b"exfat")
    monkeypatch.setattr(welcome, "drives", lambda: [volume])
    def probe(*_args, **_kwargs):
        started.set()
        release.wait(5)
        return "usb"
    monkeypatch.setattr(welcome, "storage_kind", probe)
    page.refresh_drives()
    try:
        _wait(qapp, lambda: started.is_set() and bool(page.drive_cards))
        card = page.drive_cards[0]
        assert page.drive_rows[0].available == 400
    finally:
        release.set()
    _wait(qapp, lambda: not page._drive_worker)
    assert page.drive_cards[0] is card and "USB" in card.button.accessibleName()
    selected = []
    page.scan_requested.disconnect()
    page.scan_requested.connect(selected.append)
    card.button.click()
    assert selected == [root]
    page.retranslate()
    assert "USB" in page.drive_cards[0].button.accessibleName()
