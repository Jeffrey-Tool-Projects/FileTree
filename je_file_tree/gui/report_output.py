"""Select a report on the GUI thread and check its destination on the writing thread."""

from __future__ import annotations

import os
from collections.abc import Callable

from PySide6.QtWidgets import QFileDialog, QWidget

from je_file_tree.core.export import ReportInput, ReportTarget
from je_file_tree.gui.i18n import tr

ReportInputs = tuple[ReportInput | str, ...]


def _workspace_inputs(owner: QWidget | None, previous: ReportInputs = ()) -> ReportInputs:
    while owner is not None:
        inputs = getattr(owner, "_report_inputs", None)
        if inputs is not None:
            return inputs(previous)
        owner = owner.parentWidget()
    return previous


def choose_report(parent: QWidget, title: str, name: str, file_filter: str) -> tuple[str, ReportInputs]:
    """Keep the workspace inputs from both sides of the save dialog's nested event loop."""
    requested = _workspace_inputs(parent)
    target, _ = QFileDialog.getSaveFileName(parent, title, name, file_filter)
    return target, _workspace_inputs(parent, requested) if target else ()


def checked_report(target: str, sources: ReportInputs, *, message: str | None = None) -> ReportTarget:
    """Resolve pending filenames on the worker and keep their identities through publication."""
    try:
        resolved = tuple(ReportInput(os.path.realpath(item), os.stat(item)) if isinstance(item, str) else item
                         for item in sources)
    except OSError as error:
        raise ValueError(message or str(error)) from error
    return ReportTarget.checked(target, resolved, message=message)


def target_check(target: str, sources: ReportInputs) -> Callable[[], ReportTarget | None]:
    """Prepare a localized worker check for exports that only need guarding during a comparison."""
    message = tr("overview_scans_output")

    def check() -> ReportTarget | None:
        return checked_report(target, sources, message=message) if sources else None

    return check
