"""The optional video reader receives bytes from the open file, never the file name."""

from concurrent.futures import ThreadPoolExecutor
import io
import os
import subprocess
import sys
import threading

import pytest

from je_file_tree import video_probe as probe
from je_file_tree.core.archives import ArchiveCancelledError


@pytest.fixture
def program(monkeypatch):
    """Use a real pipe and child process on every host, without requiring an installed FFprobe."""
    monkeypatch.setattr(probe, "_program", lambda _path: sys.executable)
    popen = subprocess.Popen
    children = []

    def launch(script, cancel=None):
        def start(command, **options):
            assert command[0] == sys.executable
            assert command[command.index("-protocol_whitelist") + 1] == "pipe"
            assert "hls" not in command[command.index("-format_whitelist") + 1]
            assert command[-2:] == ["-i", "pipe:0"]
            assert not options.get("shell")
            assert "FFREPORT" not in options["env"]
            if os.name == "nt":
                assert options["creationflags"] & subprocess.CREATE_NO_WINDOW
            child = popen([sys.executable, "-I", "-c", script], **options)
            children.append(child)
            if cancel:
                cancel.set()
            return child

        monkeypatch.setattr(probe.subprocess, "Popen", start)

    yield launch
    assert all(child.poll() is not None for child in children)


def test_missing_tool_does_not_touch_stream_or_use_current_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "_local_directory", lambda: None)
    probe.refresh_video_probe()
    monkeypatch.chdir(tmp_path)
    name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    (tmp_path / name).touch(mode=0o700)
    monkeypatch.setenv("PATH", os.curdir)
    stream = io.BytesIO(b"untouched")
    assert probe.probe_video(stream, 9, threading.Event()) is None
    assert stream.tell() == 0


def test_refresh_sees_an_install_in_an_existing_path_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "_local_directory", lambda: None)
    path = str(tmp_path)
    assert probe._program(path) is None
    executable = tmp_path / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    executable.touch(mode=0o700)
    probe.refresh_video_probe()
    assert probe._program(path) == str(executable)


def test_ffprobe_reads_only_the_prefix_and_accepts_mpeg_ts_program_output(program, monkeypatch):
    monkeypatch.setenv("FFREPORT", "file=forbidden")
    program("import sys; assert sys.stdin.buffer.read() == b'a' * (4<<20); print('320x180x\\n\\n320x180x')")
    stream = io.BytesIO(b"a" * (4 << 20) + b"b" * 100)
    stream.seek(20)
    assert probe.probe_video(stream, len(stream.getbuffer()), threading.Event()) == (320, 180)
    assert stream.tell() == 4 << 20


@pytest.mark.parametrize("script", ["print('0x2')", "print('not video')", "print('2x3'); exit(1)"])
def test_invalid_resolution_or_process_failure_is_diagnosable(program, script):
    program(script)
    with pytest.raises(ValueError):
        probe.probe_video(io.BytesIO(b"123"), 3, threading.Event())


def test_read_error_is_not_a_missing_executable(program):
    class Unreadable(io.BytesIO):
        def read(self, size):
            raise PermissionError

    with pytest.raises(PermissionError):
        probe.probe_video(Unreadable(), 3, threading.Event())


def test_cancel_and_deadline_stop_a_stalled_writer(program, monkeypatch):
    payload = bytes(4 << 20)
    cancel = threading.Event()
    program("import time; time.sleep(30)", cancel)
    with pytest.raises(ArchiveCancelledError):
        probe.probe_video(io.BytesIO(payload), len(payload), cancel)
    cancel.clear()
    program("import time; time.sleep(30)")
    monkeypatch.setattr(probe, "_TIMEOUT", .1)
    with pytest.raises(TimeoutError):
        probe.probe_video(io.BytesIO(payload), len(payload), cancel)


def test_only_two_probes_and_waiting_readers_can_stop(monkeypatch):
    entered = threading.Barrier(3, timeout=5)
    release = threading.Event()
    waiting = threading.Event()

    def busy(_program, _data, _cancel):
        entered.wait()
        assert release.wait(5)
        return b"4x8"

    monkeypatch.setattr(probe, "_program", lambda _path: sys.executable)
    monkeypatch.setattr(probe, "_run", busy)
    with ThreadPoolExecutor(3) as pool:
        readers = [pool.submit(probe.probe_video, io.BytesIO(b"a"), 1, threading.Event()) for _ in range(2)]
        entered.wait()
        try:
            pending = pool.submit(probe.probe_video, io.BytesIO(b"a"), 1, waiting)
            waiting.set()
            with pytest.raises(ArchiveCancelledError):
                pending.result(timeout=3)
        finally:
            release.set()
        assert all(reader.result() == (4, 8) for reader in readers)


def test_source_launch_finds_project_probe_without_activation(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "je_file_tree" / "video_probe.py"))
    (tmp_path / "start_file_tree.py").touch()
    env = tmp_path / ".venv"
    folder = env / ("Scripts" if os.name == "nt" else "bin")
    folder.mkdir(parents=True)
    (env / "pyvenv.cfg").touch()
    executable = folder / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    executable.touch(mode=0o700)
    probe.refresh_video_probe()
    try:
        assert probe._program("") == str(executable)
    finally:
        probe.refresh_video_probe()


def test_video_stream_absent_or_missing_size():
    with pytest.raises(probe.NoVideoTrackError):
        probe._dimensions(b"")
    with pytest.raises(probe.MissingDimensionsError):
        probe._dimensions(b"0x0")
