"""Select a report on the GUI thread and check its destination on the writing thread."""

from __future__ import annotations

import os
from collections.abc import Callable

from PySide6.QtWidgets import QFileDialog, QWidget
from shiboken6 import isValid

from je_file_tree.core.export import ReportInput, ReportTarget
from je_file_tree.gui.i18n import tr

ReportInputs = tuple[ReportInput | str, ...]


class ReportSourceError(ValueError):
    """A comparison file still loading could not be identified for an export."""


def report_owner(widget: QWidget | None) -> QWidget | None:
    """Find the nearest window supplying comparison inputs for this widget."""
    while widget is not None and isValid(widget):
        if getattr(widget, "_report_inputs", None) is not None:
            return widget
        widget = widget.parentWidget()
    return None


def _closing(owner: QWidget | None) -> bool:
    return owner is not None and (not isValid(owner) or getattr(owner, "_closing", False))


def choose_report(parent: QWidget, title: str, name: str, file_filter: str) -> tuple[str, ReportInputs]:
    """Keep the workspace inputs from both sides of the save dialog's nested event loop."""
    owner = report_owner(parent)
    if not isValid(parent) or _closing(owner):
        return "", ()
    requested = owner._report_inputs(()) if owner is not None else ()
    target, _ = QFileDialog.getSaveFileName(parent, title, name, file_filter)
    if not target or not isValid(parent) or _closing(owner):
        return "", ()
    current = report_owner(parent)
    if _closing(current):
        return "", ()
    return target, current._report_inputs(requested) if current is not None else requested


def checked_report(target: str, sources: ReportInputs, *, message: str | None = None,
                   source_message: str | None = None) -> ReportTarget:
    """Resolve pending filenames on the worker and keep their identities through publication."""
    try:
        resolved = tuple(ReportInput(os.path.realpath(item), os.stat(item)) if isinstance(item, str) else item
                         for item in sources)
    except (OSError, ValueError) as error:
        raise ReportSourceError(source_message or str(error)) from error
    return ReportTarget.checked(target, resolved, message=message)


def target_check(target: str, sources: ReportInputs) -> Callable[[], ReportTarget | None]:
    """Prepare a localized worker check for exports that only need guarding during a comparison."""
    message = tr("overview_scans_output")
    source_message = tr("report_source_unavailable")

    def check() -> ReportTarget | None:
        if not sources:
            return None
        return checked_report(target, sources, message=message, source_message=source_message)

    return check
