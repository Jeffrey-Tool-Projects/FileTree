"""Start the application: ``python -m je_file_tree [folder]`` or the ``je-file-tree`` command."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from PySide6.QtCore import QCoreApplication, QLocale, QSettings, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from je_file_tree import __version__
from je_file_tree.gui.autostart import _compiled_program
from je_file_tree.gui.chart_palette import palette_controller, saved_palette
from je_file_tree.gui.dialog_windows import install_dialog_windows
from je_file_tree.gui.i18n import LANGUAGES, match_language, set_language, tr
from je_file_tree.gui.icon import app_icon, claim_taskbar_button
from je_file_tree.gui import diagnostics, elevation, portable
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.window_settings import ASK_ADMIN_KEY, read_flag
from je_file_tree.gui.qt_translation import apply_qt_translation
from je_file_tree.gui.scan_worker import pace_workers
from je_file_tree.gui.text_size import saved_text_size, text_size_controller, WindowTextSize
from je_file_tree.gui.themes import ACCENT_KEY, theme_controller, valid_accent
from je_file_tree.gui.workspace import ScanWorkspace
from je_file_tree.gui.startup_state import workspace_state
from je_file_tree.gui.locale_font import apply_language_font

ORGANIZATION = "JE-Chen"
APPLICATION = "FileTree"


def _configure_interface(settings: QSettings) -> None:
    install_dialog_windows(QApplication.instance())
    language = str(settings.value("language", ""))
    if language not in LANGUAGES:
        language = match_language(QLocale.system().name())
    set_language(language)
    theme_controller().chosen_accent = valid_accent(settings.value(ACCENT_KEY, ''))
    theme_controller().apply(str(settings.value('theme', 'system')))
    palette_controller().apply(saved_palette(settings))
    text_size_controller().apply(saved_text_size(settings))
    apply_language_font(language)
    apply_qt_translation(language)


def _startup_error(settings: QSettings, reason: str) -> None:
    _configure_interface(settings)
    box = QMessageBox(QMessageBox.Icon.Warning, tr("app_title"), tr("startup_invalid", reason=reason))
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()


def create_window(settings: QSettings, folder: str | None = None) -> MainWindow:
    """Build the window in the remembered (or the system's) language, scanning ``folder`` if given."""
    _configure_interface(settings)
    window = MainWindow(settings)
    WindowTextSize(window)
    window.setWindowIcon(app_icon())
    if folder:
        window.start_scan(folder)
    return window


def wants_admin_prompt(settings: QSettings) -> bool:
    """Whether to ask for administrator rights before the window opens (Windows, not yet elevated, not turned off)."""
    return elevation.can_elevate() and read_flag(settings, ASK_ADMIN_KEY, False)


def create_workspace(settings: QSettings, folder: str | None = None) -> ScanWorkspace:
    """Build concurrent result tabs; keep create_window available for single-window integrations."""
    first = create_window(settings)
    workspace = ScanWorkspace(settings, first)
    WindowTextSize(workspace)
    workspace.setWindowIcon(app_icon())
    if folder:
        first.start_scan(folder)
    return workspace


def main(argv: Sequence[str]) -> int:
    """Run the window until it is closed; ``argv`` may hold one folder to scan right away."""
    claim_taskbar_button()  # before any window exists, or Windows files it under Python's button
    QCoreApplication.setOrganizationName(ORGANIZATION)
    QCoreApplication.setApplicationName(APPLICATION)
    QCoreApplication.setApplicationVersion(__version__)
    program, refused, settings = None, "", None
    try:
        if "--portable" in argv:
            program = _compiled_program(sys.argv[0]) if elevation.compiled() else __file__
        settings = portable.configure(program) or QSettings()
    except (OSError, ValueError) as error:
        refused = str(error)
    # Before Qt starts: a missing display or platform plugin ends the program inside QApplication.
    recording = diagnostics.begin() if settings is not None else None
    app = QApplication.instance() or QApplication([sys.argv[0], *argv])
    app.setWindowIcon(app_icon())
    if settings is None:
        _startup_error(QSettings(), refused)
        return 2
    folder = next((argument for argument in argv if not argument.startswith("-")), None)
    code = _open(app, argv, folder, settings, recording)
    if recording is not None:  # an error on the way here leaves the run without its closing line
        recording.end()
    return code


def _open(app: QApplication, argv: Sequence[str], folder: str | None, settings: QSettings,
          recording: diagnostics.Diagnostics | None) -> int:
    """Show the workspace and stay until it is closed."""
    try:
        restore = workspace_state(argv)
    except ValueError as error:
        _startup_error(settings, str(error))
        return 2
    # Like TreeSize: ask first, so every folder can be read. Declining keeps this copy.
    background = "--background" in argv
    # A copy that is itself a relaunch never asks again, even when Windows started it without the rights.
    relaunched = elevation.RELAUNCHED in argv
    if not background and not relaunched and wants_admin_prompt(settings) and elevation.relaunch_elevated(list(argv)):
        return 0
    pace_workers()  # background work waits while the window is busy
    window = create_workspace(settings, folder)
    if restore is not None:
        restore.restore(window)
    elif (not folder and not background and settings.value("index_enabled") == "yes"
          and settings.value("index_resume") == "yes"):
        root = settings.value("index_root")
        if isinstance(root, str) and root:
            window.tabs.widget(0).start_scan(root)
    window.show()
    window.start_services()
    if recording is not None:
        recording.attach(window)
    if background and window.background.can_hide:
        window.hide()
    return app.exec()


def run() -> None:
    """Entry point of the ``je-file-tree`` command."""
    sys.exit(main(sys.argv[1:]))
