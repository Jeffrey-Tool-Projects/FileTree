"""The Windows Recycle Bin move lets other threads run, and falls back to Qt only before anything moved."""

import os
import threading
import time

import pytest

from je_file_tree.core import windows_recycle
from je_file_tree.core.operations import MoveReceipt
from je_file_tree.gui import file_actions

windows = pytest.mark.skipif(os.name != "nt", reason="the Shell interface is Windows only")
disposable = pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") != "true",
                                reason="moves made-up files into the real Recycle Bin: CI's disposable machine only")


def test_the_windows_route_is_used_and_qt_only_when_the_shell_cannot_be_asked(monkeypatch):
    asked = []
    monkeypatch.setattr(file_actions, "_windows_recycle", lambda path: asked.append(path) or (True, "bin/x"))
    monkeypatch.setattr(file_actions.QFile, "moveToTrash", lambda _path: pytest.fail("Qt asked as well"))
    assert file_actions.trash_receipt("one") == MoveReceipt(True, "bin/x") and asked == ["one"]
    monkeypatch.setattr(file_actions, "_windows_recycle", lambda _path: (False, None))
    assert file_actions.trash_receipt("two") == MoveReceipt(False, None), "a refusal is not retried through Qt"

    def unavailable(_path):
        raise OSError("IFileOperation unavailable")
    monkeypatch.setattr(file_actions, "_windows_recycle", unavailable)
    monkeypatch.setattr(file_actions.QFile, "moveToTrash", lambda _path: (True, "qt-bin/x"))
    assert file_actions.trash_receipt("three") == MoveReceipt(True, "qt-bin/x")


@windows
def test_a_missing_path_is_reported_without_moving_anything(tmp_path):
    assert windows_recycle.recycle(str(tmp_path / "not-there")) == (False, None)
    assert tmp_path.exists()


@windows
@disposable
def test_a_folder_reaches_the_bin_while_another_thread_keeps_running(tmp_path):
    folder = tmp_path / "made-up"
    for index in range(40):
        (folder / f"d{index:02d}").mkdir(parents=True)
        for item in range(50):
            (folder / f"d{index:02d}" / f"f{item:02d}.txt").write_bytes(b"x")
    count, running, result = [0], [True], []

    def spin():
        while running[0]:
            count[0] += 1
            time.sleep(0.001)
    threading.Thread(target=spin, daemon=True).start()
    started = time.monotonic()
    mover = threading.Thread(target=lambda: result.append(windows_recycle.recycle(str(folder))))
    mover.start()
    mover.join()
    seconds, ticks = time.monotonic() - started, count[0]
    running[0] = False
    moved, destination = result[0]
    assert moved and destination and "$Recycle.Bin" in destination and not folder.exists()
    assert ticks > seconds * 100, f"the other thread ran {ticks} times in {seconds:.2f} s"
