"""Handle requests for launch examples before settings, scans or background work start."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication, QMessageBox

from je_file_tree import __version__
from je_file_tree.gui import elevation
from je_file_tree.gui.i18n import current_language, match_language, set_language, tr


def _requested(argv: Sequence[str]) -> bool:
    previous = ""
    for arg in argv:
        if arg in ("--portable", elevation.RELAUNCHED):
            continue
        # A literal "-h" is also a valid file name or search string.
        if arg == "--help" or (arg == "-h" and previous not in ("--name", "--contains")):
            return True
        previous = arg
    return False


def _examples(language: str) -> str:
    previous = current_language()
    try:
        set_language(language)
        return "\n".join((
            f"FileTree {__version__} - {tr('welcome_title')}",
            "",
            tr("startup_examples"),
            "je-file-tree .",
            'je-file-tree --open-search . --name "*.log" --contains "CACHE MISS"',
            "je-file-tree --open-scans old.json today.json",
            "je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt",
            "je-file-tree --version",
            "",
            tr("startup_terminal"),
            "je-file-tree-cli --help",
            "je-file-tree-cli search --help",
            "python -m je_file_tree.cli search --help",
        ))
    finally:
        set_language(previous)


def show_information(argv: Sequence[str]) -> bool:
    """Answer without starting a scan. Windowed Windows launchers have no standard output."""
    if _requested(argv):
        message = _examples(match_language(QLocale.system().name()))
    elif "--version" in argv:
        message = f"FileTree {__version__}"
    else:
        return False
    stream = sys.stdout
    if stream is None or (sys.platform == "win32" and elevation.compiled()):
        app = QApplication.instance() or QApplication([sys.argv[0]])
        QMessageBox.information(app.activeWindow(), tr("app_title"), message)
    else:
        try:
            stream.write(message + "\n")
        except UnicodeEncodeError:
            stream.write(_examples("en") + "\n")
    return True
