"""Repeat incremental and reference cleanup on a private temporary tree."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import tracemalloc

from je_file_tree.core.cleanup import find_cleanup
from je_file_tree.core.incremental_cleanup import analyse_cleanup
from je_file_tree.core.refresh import refill
from je_file_tree.core.scanner import scan


def _summary(groups):
    return [(group.key, group.size, {node.path for node in group.nodes}) for group in groups]


def measure(folder: Path, seconds: float, interval: float) -> None:
    changed = folder / "changing"
    changed.mkdir()
    stable = folder / "stable"
    stable.mkdir()
    for number in range(200):
        (stable / str(number)).touch()
    root = scan(folder).root
    branch = next(child for child in root.children if child.name == changed.name)
    cancel = threading.Event()
    previous = analyse_cleanup(root, None, cancel)
    started = time.monotonic()
    tracemalloc.start()
    iteration = 0
    while True:
        item = changed / "test.dmp"
        if iteration % 2:
            item.unlink()
        else:
            item.write_bytes(b"test")
        if refill(branch, scan(changed).root) is None:
            raise RuntimeError("Refresh failed")
        previous = analyse_cleanup(root, None, cancel, previous=previous, changed=(branch,))
        reference = find_cleanup(root, policy=previous.policy, now=previous.observed)
        if _summary(previous.groups) != _summary(reference):
            raise RuntimeError(f"Mismatch at iteration {iteration}")
        elapsed = time.monotonic() - started
        iteration += 1
        if iteration == 1 or iteration % 60 == 0 or elapsed >= seconds:
            current, peak = tracemalloc.get_traced_memory()
            print(json.dumps(dict(seconds=round(elapsed, 2), iterations=iteration, threads=threading.active_count(),
                                  python_bytes=current, peak_bytes=peak, complete=elapsed >= seconds)), flush=True)
        if elapsed >= seconds:
            break
        time.sleep(min(interval, seconds - elapsed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--interval", type=float, default=10)
    args = parser.parse_args()
    if args.seconds <= 0 or args.interval <= 0:
        parser.error("Duration and interval must be positive")
    with TemporaryDirectory(prefix="FileTree-soak-") as directory:
        measure(Path(directory), args.seconds, args.interval)
