"""The log of each run: errors, native crashes, stalls, and what a report leaves out."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from je_file_tree.core import run_log
from je_file_tree.core.run_log import RunLog, StallWatch, current_run, earlier_runs, prune, redact

_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def log(tmp_path: Path):
    made = RunLog(tmp_path / "logs", "1.2.3")
    assert made.start()
    yield made
    made.finish()
    made.close()


def _child(folder: Path, body: str) -> int:
    """Run ``body`` in its own process with a log in ``folder``, as the program does."""
    code = (f"import sys; from pathlib import Path; from je_file_tree.core.run_log import RunLog; "
            f"log = RunLog(Path({str(folder)!r}), '1.2.3'); assert log.start()\n{body}")
    return subprocess.run([sys.executable, "-c", code], cwd=_ROOT, capture_output=True,  # noqa: S603
                          check=False, timeout=60).returncode


def test_a_normal_run_is_marked_as_closed_and_hooks_are_put_back(tmp_path: Path) -> None:
    before = sys.excepthook, threading.excepthook
    log = RunLog(tmp_path / "logs", "1.2.3")
    assert log.start() and sys.excepthook != before[0]
    logging.getLogger("je_file_tree.core.example").warning("something odd")
    logging.getLogger("je_file_tree.core.example").debug("not recorded")
    log.finish()
    log.close()
    assert (sys.excepthook, threading.excepthook) == before
    record, = earlier_runs(tmp_path / "logs")
    assert record.finished and not record.crashed and "FileTree 1.2.3" in record.text
    assert "something odd" in record.text and "not recorded" not in record.text


def test_errors_of_the_window_and_of_threads_are_recorded_with_their_stack(log: RunLog, monkeypatch) -> None:
    told = []
    log.on_error = lambda: told.append(threading.current_thread().name)
    monkeypatch.setattr(log, "_previous", (lambda *_args: None, lambda _args: None))
    try:
        raise ValueError("broken step")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    thread = threading.Thread(target=lambda: 1 / 0, name="worker")
    thread.start()
    thread.join()
    record = current_run(log)
    assert record is not None and record.errors == 2 and record.crashed
    assert "ValueError: broken step" in record.text and "ZeroDivisionError" in record.text
    assert "in thread worker" in record.text and told == [threading.current_thread().name, "worker"]
    monkeypatch.undo()


@pytest.mark.parametrize(("body", "expected"), [
    ("raise RuntimeError('start failed')", "RuntimeError: start failed"),
    ("import faulthandler; faulthandler._sigsegv()", None),
    ("import threading; t = threading.Thread(target=lambda: 1 / 0); t.start(); t.join(); import os; os._exit(3)",
     "ZeroDivisionError"),
])
def test_a_run_that_ends_by_an_error_is_recognised_afterwards(tmp_path: Path, body: str, expected: str | None) -> None:
    folder = tmp_path / "logs"
    assert _child(folder, body) != 0
    record, = earlier_runs(folder)
    assert record.crashed and not record.finished
    assert expected in record.text if expected else record.fatal


def test_a_run_without_a_last_line_is_not_called_a_crash(tmp_path: Path) -> None:
    """A power cut or the Task Manager leaves the same trace as nothing going wrong."""
    folder = tmp_path / "logs"
    _child(folder, "import os; os._exit(0)")
    record, = earlier_runs(folder)
    assert not record.finished and not record.crashed


def test_a_crash_after_the_normal_end_still_counts(tmp_path: Path) -> None:
    folder = tmp_path / "logs"
    assert _child(folder, "log.finish(); import faulthandler; faulthandler._sigsegv()") != 0
    record, = earlier_runs(folder)
    assert record.crashed


def test_qt_giving_up_counts_as_a_crash(tmp_path: Path) -> None:
    """Without a display or its plugin Qt ends the program itself, on Windows past any handler."""
    folder = tmp_path / "logs"
    _child(folder, "log.write('Qt fatal: no platform plugin'); import os; os._exit(3)")
    record, = earlier_runs(folder)
    assert record.crashed


def test_a_run_still_going_is_neither_listed_nor_removed(log: RunLog) -> None:
    assert log.path is not None
    assert earlier_runs(log.folder) == []
    prune(log.folder, keep=0)
    assert log.path.exists()


def test_only_own_old_logs_are_removed(tmp_path: Path) -> None:
    folder = tmp_path / "logs"
    folder.mkdir()
    for day in range(1, 5):
        (folder / f"run-202601{day:02d}T000000000000-1.log").write_text("x", encoding="utf-8")
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    (folder / "run-20260101T000000000000-1.log.bak").write_text("mine", encoding="utf-8")
    prune(folder, keep=2)
    assert sorted(path.name for path in folder.iterdir()) == [
        "notes.txt", "run-20260101T000000000000-1.log.bak", "run-20260103T000000000000-1.log",
        "run-20260104T000000000000-1.log"]


def test_a_linked_log_folder_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    target.mkdir()
    link = tmp_path / "logs"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("creating a link needs rights this account does not have")
    assert not RunLog(link, "1").start() and list(target.iterdir()) == []


def test_an_unusable_folder_leaves_the_program_without_a_log(tmp_path: Path) -> None:
    (tmp_path / "logs").write_text("a file", encoding="utf-8")
    before = sys.excepthook
    log = RunLog(tmp_path / "logs", "1")
    assert not log.start() and sys.excepthook is before
    log.write("nowhere")
    log.finish()
    log.close()


def test_a_repeating_warning_cannot_fill_the_disk(log: RunLog) -> None:
    for _ in range(200):
        log.write("x" * 10_000)
    log.finish()
    assert log.path is not None and log.path.stat().st_size < run_log.MAX_BYTES + 20_000
    assert log.path.read_text(encoding="utf-8").rstrip().endswith("== closed normally")


def test_a_window_that_stops_answering_is_recorded_with_its_stack_and_duration(log: RunLog) -> None:
    watch = StallWatch(log, stall=0.2, step=0.02)
    watch.start()

    def stuck_step() -> None:
        time.sleep(0.6)

    stuck_step()
    watch.beat()
    deadline = time.monotonic() + 5
    while "responding again" not in current_run(log).text and time.monotonic() < deadline:
        watch.beat()
        time.sleep(0.02)
    watch.stop()
    record = current_run(log)
    assert record.stuck == 1 and "stuck_step" in record.text and "responding again" in record.text
    assert record.text.index("Thread window:") < record.text.index("stuck_step")


def test_a_window_that_answers_leaves_no_trace(log: RunLog) -> None:
    watch = StallWatch(log, stall=5, step=0.01)
    watch.start()
    time.sleep(0.1)
    watch.stop()
    assert current_run(log).stuck == 0 and not watch.is_alive()


@pytest.mark.parametrize(("line", "expected"), [
    (r'  File "C:\Users\Ann Lee\App\je_file_tree\gui\main.py", line 3, in go',
     '  File "je_file_tree/gui/main.py", line 3, in go'),
    ('  File "/home/ann/venv/lib/other/tool.py", line 9, in run', '  File "tool.py", line 9, in run'),
    (r"OSError: [WinError 5] Access is denied: 'C:\Users\Ann Lee\My plans.docx'",
     "OSError: [WinError 5] Access is denied: '…'"),
    ("KeyError: 'salary list'", "KeyError: '…'"),
    ("AttributeError: 'NoneType' object has no attribute 'path'",
     "AttributeError: 'NoneType' object has no attribute 'path'"),
    (r"Cannot open D:\Private files\2026 budget.xlsx", "Cannot open <path>"),
    (r"Cannot open \\server\share\a b.txt", "Cannot open <path>"),
    ("Cannot open /home/ann/a b.txt", "Cannot open <path>"),
    ("skipped budget-2026.xlsx twice", "skipped <name> twice"),
    ("WARNING je_file_tree.core.node: slow", "WARNING je_file_tree.core.node: slow"),
    ("run by ann on LEE-PC", "run by <user> on <user>"),
    ("UserWarning: annotated", "UserWarning: annotated"),
])
def test_a_report_leaves_out_paths_names_and_the_account(line: str, expected: str) -> None:
    assert redact(line, names=("LEE-PC", "ann")) == expected


def test_source_lines_of_the_program_stay_readable() -> None:
    text = '  File "C:\\x\\je_file_tree\\a.py", line 1, in go\n    self.tabs.close()\n    ~~~~~~~~~~^^\nOSError: a.txt'
    assert redact(text, names=()) == (
        '  File "je_file_tree/a.py", line 1, in go\n    self.tabs.close()\n    ~~~~~~~~~~^^\nOSError: <name>')


def test_this_account_and_computer_are_left_out_without_being_told(monkeypatch) -> None:
    monkeypatch.setattr(run_log.socket, "gethostname", lambda: "OFFICE-12")
    monkeypatch.setattr(run_log.getpass, "getuser", lambda: "marianne")
    text = redact(f"marianne at office-12 in {os.path.expanduser('~')}")
    assert "marianne" not in text and "office" not in text and os.path.basename(os.path.expanduser("~")) not in text


@pytest.mark.parametrize("line", ["-" * 200_000, "a-" * 100_000, "(" * 200_000, "word " * 40_000],
                         ids=("dashes", "hyphens", "brackets", "words"))
def test_a_very_long_line_is_cut_quickly(line: str) -> None:
    started = time.perf_counter()
    shown = redact(line, ())
    assert time.perf_counter() - started < 5  # 0.08 s here; without the limit, minutes
    assert len(shown) < 2100
    assert "(+" in shown


def test_cutting_a_long_line_leaves_no_half_name() -> None:
    line = "ValueError: " + "x " * 990 + "private-letter-to-a-friend.docx 'and a quoted secret' " + "y " * 500
    shown = redact(line, ())
    assert "private" not in shown
    assert "secret" not in shown
