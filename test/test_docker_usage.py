"""Test the explicit local builder survey without starting Docker."""

import os
import subprocess
import threading
from unittest.mock import MagicMock

import pytest

from je_file_tree import docker_usage as usage


@pytest.fixture
def cli(tmp_path, monkeypatch):
    directory = tmp_path / "bin"
    directory.mkdir()
    program = directory / ("docker.exe" if os.name == "nt" else "docker")
    program.touch(mode=0o700)
    monkeypatch.setenv("PATH", str(directory))
    start = MagicMock()
    process = start.return_value.__enter__.return_value
    process.returncode = 0
    process.communicate.return_value = (b"Images\t14GB\r\nBuild Cache\t1.25GB\r\n", None)
    monkeypatch.setattr(usage.subprocess, "Popen", start)
    return start, process, program


def test_query_ignores_remote_context_and_reports_build_cache_only(cli, monkeypatch):
    start, process, program = cli
    monkeypatch.setenv("DOCKER_CONTEXT", "remote")
    monkeypatch.setenv("DOCKER_HOST", "ssh://remote")
    assert usage.docker_build_cache(threading.Event()) == "1.25GB"
    args, kwargs = start.call_args
    command, = args
    assert command[:2] == [str(program), "--host"]
    assert command[2].startswith(("npipe:////./pipe/", "unix:///"))
    assert command[3:] == ["system", "df", "--format", "{{.Type}}\t{{.Size}}"]
    assert not any(key.startswith("DOCKER_") for key in kwargs["env"])
    assert kwargs["cwd"] == program.parent
    assert kwargs["stdin"] == subprocess.DEVNULL and not kwargs.get("shell")
    assert kwargs["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process.kill.assert_not_called()


@pytest.mark.parametrize(("output", "status", "expected"), [
    (b"Build Cache\t0B\n", 0, "0B"),
    (b"Build Cache\t8.3kB\n", 0, "8.3kB"),
    (b"Build Cache\t10MB\n", 1, None),
    (b"Images\t1GB\nLocal Volumes\t4GB\n", 0, None),
    (b"Build Cache\tunknown\n", 0, None),
    (b"Build Cache\t1MB<script>", 0, None),
])
def test_unknown_size_is_distinct_from_empty_cache(cli, output, status, expected):
    _, process, _ = cli
    process.communicate.return_value = (output, None)
    process.returncode = status
    assert usage.docker_build_cache(threading.Event()) == expected


def test_skip_working_directory_and_relative_path(cli, monkeypatch):
    start, _, program = cli
    monkeypatch.chdir(program.parent)
    assert usage.docker_build_cache(threading.Event()) is None
    monkeypatch.chdir(program.parent.parent)
    monkeypatch.setenv("PATH", "bin")
    assert usage.docker_build_cache(threading.Event()) is None
    start.assert_not_called()


def test_no_launch_on_cancel_and_unavailable_executable(cli):
    start, _, _ = cli
    cancel = threading.Event()
    cancel.set()
    assert usage.docker_build_cache(cancel) is None
    start.assert_not_called()
    start.side_effect = PermissionError
    assert usage.docker_build_cache(threading.Event()) is None


@pytest.mark.parametrize("timeout", [False, True])
def test_cancel_or_timeout_reaps_stalled_cli(cli, timeout, monkeypatch):
    _, process, _ = cli
    cancel = threading.Event()

    def stall(**kwargs):
        if kwargs:
            cancel.set()
            raise subprocess.TimeoutExpired("docker", usage._POLL)
        return b"Build Cache\t1GB", None

    process.communicate.side_effect = stall
    if timeout:
        monkeypatch.setattr(usage, "_TIMEOUT", 0)
    assert usage.docker_build_cache(cancel) is None
    process.kill.assert_called_once_with()
    process.communicate.assert_called_with()


def test_storage_includes_images_without_adding_shared_layers(cli):
    start, process, _ = cli
    process.communicate.return_value = (b"Images\t14GB\nBuild Cache\t1GB\nLocal Volumes\t8MB\n"
                                        b"Containers\t0B\nImages\tbad\n", None)
    assert usage.docker_storage(threading.Event()) == {
        "Images": "14GB", "Build Cache": "1GB", "Local Volumes": "8MB", "Containers": "0B"}
    assert start.call_count == 1
