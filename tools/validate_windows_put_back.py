"""Put items back from the real Windows Recycle Bin that FileTree did not move there, on owned fixtures only.

The tool creates a fresh scratch folder with its own files, moves them to the Recycle Bin with
``QFile.moveToTrash`` directly (so FileTree knows nothing of them, as after a deletion in Explorer), lists the real
bin in the contents window and puts back only the items whose original path lies in the scratch folder. One original
path is occupied first, so that item must be refused; the arrival is then renamed aside and the item put back on its
own, leaving nothing of the fixture in the bin.

Only FileTree's own questions are answered, and only after every path in them was checked to lie in the scratch
folder. The other items in the bin are compared before and after by a digest and never named. JSON evidence goes to
standard output; the scratch folder is removed at the end unless an item could not be put back, in which case the
evidence names it and nothing is removed. Run: ``py -3 tools/validate_windows_put_back.py [--parent FOLDER]``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
import shutil
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QFile, QItemSelectionModel  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from je_file_tree.core.operation_journal import OperationJournal  # noqa: E402
from je_file_tree.core.protected import protected_places  # noqa: E402
from je_file_tree.core.trash_items import TrashItem, list_trash  # noqa: E402
from je_file_tree.gui.put_back import PutBackHost  # noqa: E402
from je_file_tree.gui.trash_view import TrashContentsDialog  # noqa: E402

_TIMEOUT = 120
_FILES = {"letter.txt": b"l" * 5_000, "photo.jpg": b"p" * 250_000, "no extension": b"n" * 10,
          "shortcut.lnk": b"s" * 900, "page.url": b"[InternetShortcut]\r\n", ".hidden": b"h",
          "名稱 with spaces.docx": b"w" * 70_000, "folder/a.log": b"a" * 40_000, "folder/deep/b.log": b"b" * 60_000}


class ProbeError(RuntimeError):
    """An expectation failed; the message says which one."""


def _require(condition: object, message: str) -> None:
    if not condition:
        raise ProbeError(message)


def _wait(app: QApplication, done: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + _TIMEOUT
    while not done():
        _require(time.monotonic() < deadline, f"timed out: {what}")
        app.processEvents()
        time.sleep(0.005)


def _own(item: TrashItem, scratch: Path) -> bool:
    return os.path.normcase(item.original).startswith(os.path.normcase(str(scratch)) + os.sep)


def _others(root: str, scratch: Path) -> str:
    """One digest of every item in the bin that is not the tool's own, so none has to be named."""
    listing = list_trash(root)
    _require(listing.complete, "the bin could not be listed completely")
    lines = sorted(repr(item) for item in listing.items if not _own(item, scratch))
    return hashlib.sha256("\n".join(lines).encode("utf-8", "surrogatepass")).hexdigest()


def _digests(folder: Path) -> dict[str, str]:
    return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


class _Answers:
    """Say Yes to a question only when every path in it is the tool's own."""

    def __init__(self, scratch: Path) -> None:
        self.scratch, self.texts = scratch, []

    def reply(self) -> Callable[[QMessageBox], QMessageBox.StandardButton]:
        """A plain function to stand in for ``QMessageBox.exec``, which passes the box as its argument."""
        def answer(box: QMessageBox) -> QMessageBox.StandardButton:
            return self._answer(box)
        return answer

    def _answer(self, box: QMessageBox) -> QMessageBox.StandardButton:
        self.texts.append(box.text())
        paths = [line[2:] for line in box.text().splitlines() if line.startswith("• ")]
        own = paths and all(path.startswith(str(self.scratch) + os.sep) for path in paths)
        return QMessageBox.StandardButton.Yes if own else QMessageBox.StandardButton.No


def _put_back(app: QApplication, dialog: TrashContentsDialog, scratch: Path) -> int:
    """Select the tool's own items in the list, press *Put back* and wait; how many were selected."""
    dialog.refresh()
    _wait(app, lambda: dialog._worker is None, "listing the bin")
    flags = QItemSelectionModel.SelectionFlag
    dialog.view.clearSelection()
    for row in range(dialog.proxy.rowCount()):
        index = dialog.proxy.index(row, 0)
        if _own(dialog.model.row_at(dialog.proxy.mapToSource(index).row()), scratch):
            dialog.view.selectionModel().select(index, flags.Select | flags.Rows)
    chosen = dialog.selected()
    _require(chosen and all(_own(item, scratch) for item in chosen), "only the tool's own items may be selected")
    dialog.put_back_button.click()
    _wait(app, lambda: not dialog.put_back.busy and dialog._worker is None, "putting back")
    return len(chosen)


def _run(app: QApplication, scratch: Path) -> dict[str, object]:
    files = scratch / "files"
    for name, data in _FILES.items():
        path = files / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    before, root = _digests(files), scratch.drive + "\\"
    others = _others(root, scratch)
    for path in sorted(files.iterdir()):
        _require(QFile.moveToTrash(str(path)), "Windows did not take a file of the tool")
    _require(not list(files.iterdir()), "the files should be in the bin now")
    arrival = files / "letter.txt"
    arrival.write_bytes(b"the newer one")
    answers = _Answers(scratch)
    QMessageBox.exec = answers.reply()
    journal = OperationJournal(scratch / "journal")
    dialog = TrashContentsDialog([root], root, "auto", host=PutBackHost(journal, protected_places()))
    try:
        started = time.perf_counter()
        first = _put_back(app, dialog, scratch)
        seconds = time.perf_counter() - started
        _require(arrival.read_bytes() == b"the newer one", "the arrival was overwritten")
        arrival.rename(scratch / "arrival.txt")
        second = _put_back(app, dialog, scratch)
        status = dialog.status.text()
    finally:
        dialog.shutdown()
    _require(_digests(files) == before, "the files that came back differ")
    _require(not [item for item in list_trash(root).items if _own(item, scratch)], "an item stayed in the bin")
    _require(_others(root, scratch) == others, "another item of the bin changed")
    records = journal.recent().records
    _require(all(record.reason == "put_back" and record.outcome.status == "restored" for record in records),
             "the journal differs")
    return {"passed": True, "selected": [first, second], "restored": len(records), "files": len(before),
            "first_seconds": round(seconds, 2), "other_items_unchanged": True, "status": status,
            "questions": [text.replace(str(scratch), "<scratch>") for text in answers.texts],
            "notes": sorted({record.outcome.detail for record in records})}


def main() -> int:
    """Run the probe on Windows; 0 when everything came back."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--parent", type=Path, help="where to make the scratch folder (default: the temporary folder)")
    options = parser.parse_args()
    if sys.platform != "win32":
        parser.error("this probe needs the Windows Recycle Bin")
    app = QApplication.instance() or QApplication([])
    scratch = Path(tempfile.mkdtemp(prefix="filetree-put-back-", dir=options.parent)).resolve()
    try:
        evidence = _run(app, scratch)
    except (OSError, ProbeError) as error:
        left = [item.original for item in list_trash(scratch.drive + "\\").items if _own(item, scratch)]
        print(json.dumps({"passed": False, "error": str(error), "scratch": str(scratch), "in_bin": left},
                         ensure_ascii=False, indent=2))
        return 1
    shutil.rmtree(scratch)  # only this run's own folder, after everything came back
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
