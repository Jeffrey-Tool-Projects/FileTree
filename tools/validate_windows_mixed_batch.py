"""Move a mixed-source review batch to the real Windows Recycle Bin and undo it, on owned fixtures only.

The tool creates a fresh scratch folder, scans it in an offscreen main window with isolated settings,
stages its own files from all four review sources and sends them through the ordinary review queue,
``TrashWorker`` (``QFile.moveToTrash``) and ``UndoWorker`` (the Shell's canonical undelete). One
original path is re-occupied before the undo, so that item must be refused before any Shell call:
no Windows collision question can appear. The arrival is then renamed aside (never deleted) and the
refused item is restored on its own, leaving nothing of the fixture in the Recycle Bin.

Only FileTree's own questions are answered, and only after every chosen path was checked to lie in
the scratch folder; every platform move is checked the same way. Free space and the drive's Recycle
Bin totals are read before and after each step. JSON evidence goes to standard output; the scratch
folder is removed at the end unless an item could not be restored, in which case the evidence names
it and nothing is removed. Run: ``py -3 tools/validate_windows_mixed_batch.py [--parent FOLDER] [--later]``.

With ``--later`` the 30-second Undo offer runs out first, and both restores go through the plans kept for
*Recent actions* instead of the status-bar button.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QStandardPaths  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

from je_file_tree.core import recycle_shell  # noqa: E402
from je_file_tree.core.operation_journal import OperationJournal  # noqa: E402
from je_file_tree.core.review_queue import Source  # noqa: E402
from je_file_tree.core.trash_size import trash_usage  # noqa: E402
from je_file_tree.core.windows_restore import prepare_windows_restore, restore_windows  # noqa: E402
from je_file_tree.gui import file_actions, main_window  # noqa: E402
from je_file_tree.gui.app import create_window  # noqa: E402
from je_file_tree.gui.cleanup_review import CleanupReview  # noqa: E402
from je_file_tree.gui.kept_undo import KEPT  # noqa: E402
from je_file_tree.gui.tree_model import NODE_ROLE  # noqa: E402

_TIMEOUT = 600
_MANY = 3000  # entries that give ``logs`` a real NTFS index size (1.5 MiB here), as a large folder has
_OLD = time.time() - 400 * 86400
_PAYLOADS = {"video.bin": b"v" * 300_000, "memory.dmp": b"d" * 200_000,
             "copy-a.jpg": b"j" * 150_000, "copy-b.jpg": b"j" * 150_000,
             "logs/a.log": b"a" * 40_000, "logs/b.log": b"b" * 60_000, "notes.txt": b"n" * 100_000}


class ProbeError(RuntimeError):
    """A probe expectation failed; the message says which one."""


def require(condition: bool, message: str) -> None:
    """Raise ``ProbeError`` with ``message`` unless ``condition`` holds."""
    if not condition:
        raise ProbeError(message)


def inside(scratch: Path, paths: list[str]) -> bool:
    """Whether every path is strictly inside ``scratch`` (case-insensitive, no ``..`` escapes)."""
    base = os.path.normcase(os.path.abspath(scratch))
    for path in paths:
        full = os.path.normcase(os.path.abspath(path))
        if full == base or os.path.commonpath((base, full)) != base:
            return False
    return True


def digests(root: Path) -> dict[str, str]:
    """SHA-256 of every fixture payload that currently exists, keyed by its relative path."""
    found = {}
    for name in _PAYLOADS:
        path = root / name
        if path.is_file():
            found[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def make_fixtures(root: Path) -> dict[str, str]:
    """Write the fixture files with old modification times; return their expected digests."""
    for name, data in _PAYLOADS.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        os.utime(path, (_OLD, _OLD))
    for index in range(_MANY):
        (root / "logs" / f"entry-with-a-long-name-{index:05d}.log").touch()
    os.utime(root / "logs", (_OLD, _OLD))
    return {name: hashlib.sha256(data).hexdigest() for name, data in _PAYLOADS.items()}


def _volume(root: Path) -> dict:
    usage = trash_usage(os.path.splitdrive(str(root))[0] + "\\")
    bin_totals = {} if usage is None else {"bytes": usage.size, "items": usage.count,
                                           "complete": usage.complete, "error": usage.error}
    return {"free": shutil.disk_usage(root).free, "bin": bin_totals}


def _wait(app: QApplication, predicate: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + _TIMEOUT
    while not predicate():
        require(time.monotonic() < deadline, f"Timed out waiting for {what}")
        app.processEvents()
        time.sleep(0.01)


def _child(node, name: str):
    return next(child for child in node.children if child.name == name)


class _Probe:
    """One run: the window, the patched questions and the evidence collected along the way."""

    def __init__(self, app: QApplication, scratch: Path, evidence: dict, *, later: bool = False) -> None:
        self.app, self.scratch, self.evidence, self.later = app, scratch, evidence, later
        self.fixtures = scratch / "fixtures"
        self.patches: list[tuple[object, str, object]] = []
        self.questions: list[str] = []
        self.shell_calls: list[str] = []
        self.moved_at = 0.0
        evidence["questions"] = self.questions

    def patch(self, owner: object, name: str, value: object) -> None:
        """Replace ``owner.name`` for this run; ``unpatch`` puts every original back."""
        self.patches.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    def unpatch(self) -> None:
        """Restore every patched attribute, newest first."""
        for owner, name, value in reversed(self.patches):
            setattr(owner, name, value)

    def relative(self, path: str) -> str:
        """``path`` relative to the fixture folder, for readable evidence."""
        return os.path.relpath(path, self.fixtures)

    def approve_owned_fixtures(self) -> None:
        """Answer FileTree's own review and confirmation; refuse anything outside the scratch folder."""
        scratch, questions, app = self.scratch, self.questions, self.app
        original_move, original_undelete = file_actions.trash_receipt, recycle_shell.RecycleItem.undelete

        def review(dialog):
            dialog.select_all.click()
            _wait(app, lambda: dialog.estimate is not None, "the review estimate")
            chosen = [node.path for node in dialog.selected_nodes()]
            require(inside(scratch, chosen), "Review offered a path outside the scratch folder")
            questions.append("review:" + ",".join(sorted(self.relative(path) for path in chosen)))
            return QDialog.DialogCode.Accepted

        def confirm(_parent, title, *_args, **_kwargs):
            questions.append("confirm:" + title)
            return QMessageBox.StandardButton.Yes

        def move(path):
            require(inside(scratch, [path]), "A move outside the scratch folder was requested")
            return original_move(path)

        def undelete(item, *, window: int = 0) -> None:
            self.shell_calls.append(self.relative(item.source))
            original_undelete(item, window=window)

        self.patch(CleanupReview, "exec", review)
        self.patch(main_window, "confirm_entry_move", confirm)
        self.patch(file_actions, "trash_receipt", move)
        self.patch(recycle_shell.RecycleItem, "undelete", undelete)
        self.patch(QMessageBox, "exec", lambda box: questions.append("notice:" + box.text())
                   or QMessageBox.StandardButton.Ok)

    def find_duplicates(self, window, root) -> None:
        """Run the panel's real exact search, then choose ``copy-a.jpg`` as the kept copy in its list."""
        panel = window.results.duplicates
        panel.min_size.setCurrentIndex(panel.min_size.findData(1))
        panel.start()
        _wait(self.app, lambda: not panel.running and panel.verified_groups is not None, "the duplicate search")
        group, = panel.verified_groups
        require({node.name for node in group.files} == {"copy-a.jpg", "copy-b.jpg"}, "Unexpected duplicate group")
        model, keeper = panel.view.model(), _child(root, "copy-a.jpg")
        parent = model.index(0, 0)
        row = next(r for r in range(model.rowCount(parent)) if model.index(r, 0, parent).data(NODE_ROLE) is keeper)
        panel.view.setCurrentIndex(model.index(row, 0, parent))
        panel.choose_kept_copy()
        _wait(self.app, lambda: panel.verified_groups and panel.verified_groups[0].kept is keeper, "the kept copy")

    def stage(self, window, root) -> None:
        """Queue a file from two sources, a folder plus its own child, a cleanup hit and a duplicate."""
        controller = window.review_queue
        logs = _child(root, "logs")
        controller.add([_child(root, "video.bin"), _child(logs, "a.log")], Source.MEDIA)
        controller.add([_child(root, "video.bin"), _child(root, "memory.dmp"), logs], Source.RECLAIM)
        controller.add([_child(root, "memory.dmp")], Source.CLEANUP)
        controller.add([_child(root, "copy-b.jpg"), _child(root, "copy-a.jpg")], Source.DUPLICATES)
        self.evidence["staged"] = {self.relative(node.path): sorted(source.value for source in sources)
                                   for node, sources in controller._plan().sources.items()}

    def move(self, window) -> None:
        """Send the queue through the ordinary review and Recycle Bin move; record both volumes."""
        app, results, controller, evidence = self.app, window.results, window.review_queue, self.evidence
        _wait(app, lambda: not (window.operation_busy or results.duplicates.running or results.cleanup.busy),
              "the analyses before the review")
        evidence["before"] = _volume(self.fixtures)
        controller.review()
        _wait(app, lambda: window._trash_worker is not None or not controller.queue, "the move to start")
        _wait(app, lambda: window._trash_worker is None and window._worker is None, "the move")
        self.moved_at = time.monotonic()
        evidence["after_move"] = _volume(self.fixtures)
        records = OperationJournal(self.scratch / "journal").recent().records
        evidence["moved"] = sorted(self.relative(r.source) for r in records if r.outcome.status == "moved")
        observation = next((r.observation for r in records if r.observation is not None), None)
        if observation is not None:
            evidence["observation"] = {"estimate": observation.estimate, "before": observation.before,
                                       "after": observation.after, "delta": observation.delta}
        require(set(digests(self.fixtures)) == {"copy-a.jpg", "notes.txt"},
                f"Unexpected files left after the move: {sorted(digests(self.fixtures))}")

    def undo_with_conflict(self, window) -> dict:
        """Occupy one original path, undo the batch, and check the arrival and the Shell calls."""
        entries = {self.relative(entry.plan.origin.path): entry for entry in window._undo.entries}
        self.evidence["undo_offered"] = sorted(entries)
        (self.fixtures / "video.bin").write_bytes(b"new arrival")
        if self.later:
            _wait(self.app, lambda: not window._undo.entries, "the offer to run out")
            require(not self.shell_calls, "Something was restored without a request")
        started = time.monotonic()
        if self.later:
            self.evidence["seconds_after_move"] = round(started - self.moved_at, 1)
            self.restore_kept(window, list(entries.values()))
        else:
            window._undo.undo()
        _wait(self.app, lambda: window._undo.worker is None, "the undo")
        self.evidence["undo_seconds"] = round(time.monotonic() - started, 3)
        self.evidence["after_undo"] = _volume(self.fixtures)
        self.evidence["undo_shell_calls"] = sorted(self.shell_calls)
        history = OperationJournal(self.scratch / "journal").recent().records
        self.evidence["undo"] = {self.relative(r.source): [r.outcome.status, r.outcome.detail]
                                 for r in history if r.reason == "undo"}
        require((self.fixtures / "video.bin").read_bytes() == b"new arrival", "The arrival was overwritten")
        require("video.bin" not in self.shell_calls, "The Shell was asked to restore over an arrival")
        return entries

    def restore_kept(self, window, entries: list) -> None:
        """Ask for the entries as Recent actions does, once the window is idle again."""
        _wait(self.app, lambda: not window._undo._blocked(), "the window to be idle")
        require(window._undo.restore([entry.record.id for entry in entries]), "The kept items were refused")

    def restore_refused_later(self, window, entry) -> None:
        """Rename the arrival aside and ask for the refused item again: it must still be on offer."""
        (self.fixtures / "video.bin").rename(self.fixtures / "arrival-kept.bin")
        before = len(self.shell_calls)
        self.restore_kept(window, [entry])
        _wait(self.app, lambda: window._undo.worker is None, "the second restore")
        require(not KEPT.get([entry.record.id]), "The restored item is still on offer")
        self.evidence["conflict_restore"] = {"restored": (self.fixtures / "video.bin").exists(),
                                             "shell_calls": len(self.shell_calls) - before}
        self.evidence["after_conflict_restore"] = _volume(self.fixtures)

    def restore_refused(self, entry) -> None:
        """Rename the arrival aside (never delete it) and restore the refused entry on its own."""
        (self.fixtures / "video.bin").rename(self.fixtures / "arrival-kept.bin")
        plan = prepare_windows_restore(entry.plan.origin, actual=entry.plan.trashed)
        before, started = len(self.shell_calls), time.monotonic()
        result = restore_windows(plan)
        self.evidence["conflict_restore"] = {"restored": result.restored, "error": result.error,
                                             "shell_calls": len(self.shell_calls) - before,
                                             "seconds": round(time.monotonic() - started, 3)}
        self.evidence["after_conflict_restore"] = _volume(self.fixtures)

    def run(self) -> None:
        """Create, scan, stage, move, undo with a conflict, then restore the refused entry."""
        self.fixtures.mkdir()
        expected = make_fixtures(self.fixtures)
        settings = QSettings(str(self.scratch / "settings.ini"), QSettings.Format.IniFormat)
        for key, value in (("check_updates", False), ("history_enabled", False), ("language", "en")):
            settings.setValue(key, value)
        window = create_window(settings)
        window._journal = OperationJournal(self.scratch / "journal")
        self.approve_owned_fixtures()
        try:
            window.start_scan(str(self.fixtures))
            _wait(self.app, lambda: window.results.outcome is not None, "the scan")
            cleanup = window.results.cleanup
            _wait(self.app, lambda: cleanup.proposal_summary is not None and window.results.adviser.ready
                  and not cleanup.busy, "the cleanup analysis")
            root = window.results.tree_model.root
            self.find_duplicates(window, root)
            self.stage(window, root)
            self.move(window)
            entries = self.undo_with_conflict(window)
            if self.later:
                self.restore_refused_later(window, entries["video.bin"])
            else:
                self.restore_refused(entries["video.bin"])
            self.evidence["logs_index_size"] = os.lstat(self.fixtures / "logs").st_size
            self.evidence["digests_match"] = (digests(self.fixtures) == expected
                                              and len(os.listdir(self.fixtures / "logs")) == _MANY + 2)
        finally:
            window.close()
            _wait(self.app, lambda: window._close_ready, "the window to close")
            window.deleteLater()


def main() -> int:
    """Run the probe in a fresh scratch folder and print the JSON evidence."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--parent", type=Path, default=Path(tempfile.gettempdir()),
                        help="local NTFS folder that receives the fresh scratch folder")
    parser.add_argument("--later", action="store_true",
                        help="let the Undo offer run out and restore through the plans kept for Recent actions")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("this probe uses the Windows Recycle Bin")
    QStandardPaths.setTestModeEnabled(True)
    app = QApplication(["validate_windows_mixed_batch"])
    scratch = Path(tempfile.mkdtemp(prefix="FileTree-mixed-", dir=args.parent))
    evidence: dict = {"scratch": str(scratch)}
    probe = _Probe(app, scratch, evidence, later=args.later)
    try:
        probe.run()
        evidence["complete"] = True
    except Exception as exc:  # noqa: BLE001 - report every failure together with the fixtures left behind
        evidence["complete"], evidence["error"] = False, f"{type(exc).__name__}: {exc}"
    finally:
        probe.unpatch()
    leftover = sorted(name for name in _PAYLOADS if not (scratch / "fixtures" / name).exists())
    evidence["not_restored"] = leftover
    if evidence["complete"] and not leftover:
        shutil.rmtree(scratch)
        evidence["scratch_removed"] = True
    print(json.dumps(evidence, ensure_ascii=False, indent=1))
    return 0 if evidence["complete"] and evidence.get("digests_match") and not leftover else 1


if __name__ == "__main__":
    sys.exit(main())
