"""Opening the last result of a folder at once: the setting, where results are kept, and what the window says.

Off until the user turns it on, because a saved result holds the name of every entry
(``core/last_result.py``). ``core/reopen.py`` decides when one can be used.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSettings, QStandardPaths

from je_file_tree.core.formatting import format_count, format_time
from je_file_tree.core.last_result import LastResults
from je_file_tree.core.node import Node, folder_holding
from je_file_tree.core.reopen import KeptScan
from je_file_tree.core.scanner import ScanOptions
from je_file_tree.gui import elevation, portable
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_settings import read_flag

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow
    from je_file_tree.gui.scan_worker import ScanOutcome

ENABLED_KEY = "keep_last_results"
RESUME_KEY, ROOT_KEY = "index_resume", "index_root"  # shared with the local index (``gui/index_options.py``)


def results_folder() -> Path:
    """FileTree's own folder for saved results."""
    folder = portable.location(QStandardPaths.CacheLocation)
    if not folder or not Path(folder).is_absolute():
        raise OSError("No application cache directory")
    return Path(folder) / "last-results"


def enabled(settings: QSettings) -> bool:
    """Whether the user asked to keep the last result of each folder."""
    return read_flag(settings, ENABLED_KEY, False)


def kept_scan(settings: QSettings, path: object, options: ScanOptions, *, fresh: bool) -> KeptScan | None:
    """What a scan of ``path`` may do with saved results; None while turned off or for several folders at once."""
    if not isinstance(path, str) or not enabled(settings):
        return None
    try:
        store = LastResults(results_folder())
    except OSError:
        return None
    # Everything that decides what the tree holds; how fast it is read plays no part.
    scope = repr((options.include_hidden, options.exclude, options.file_times, options.windows_owners,
                  options.exact_windows_allocation, options.count_hard_links, elevation.is_elevated()))
    return KeptScan(store, path, scope, options, fresh=fresh)


def folder_at_start(settings: QSettings) -> str | None:
    """The folder to open when the program starts without one, if the user asked for that."""
    if settings.value(RESUME_KEY) != "yes" or not (settings.value("index_enabled") == "yes" or enabled(settings)):
        return None
    root = settings.value(ROOT_KEY)
    return root if isinstance(root, str) and root else None


def notice_text(outcome: ScanOutcome | None) -> str:
    """What the details pane says about a reopened result; empty for an ordinary scan."""
    if outcome is None or outcome.saved is None:
        return ""
    when = format_time(outcome.saved)
    if not outcome.current:
        return tr("reopened_older", time=when)
    return tr("reopened_current", time=when, count=format_count(outcome.refreshed))


def show_older(window: MainWindow, outcome: ScanOutcome) -> None:
    """Show an earlier result while its folder is scanned again; the scan's bar stays."""
    window.results.show_outcome(outcome)
    window.results.scan_bar.start()
    window.statusBar().showMessage(notice_text(outcome))
    window._update_actions()


def showing_older(window: MainWindow) -> bool:
    """Whether an earlier result is on screen that a running or stopped scan has not replaced."""
    outcome = window.results.outcome
    return outcome is not None and not outcome.current


def path_to_keep(window: MainWindow) -> str | None:
    """The entry selected in an earlier result, to be selected again in the new one."""
    selected = window.results.selected_node() if showing_older(window) else None
    return selected.path if selected is not None else None


def select_again(window: MainWindow, root: Node, path: str | None) -> None:
    """Select the entry at ``path``, or the folder still holding it."""
    if path is None or (folder := folder_holding(root, path)) is None:
        return
    window.results.select_node(next((child for child in folder.children if child.path == path), folder))
