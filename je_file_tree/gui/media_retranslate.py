"""Re-read the fixed texts of the media page after a language change (UI plan #309).

The page is built once and can stay open across a language switch. Status lines that follow the survey
update with its next step; the captions, choices and column titles listed here change at once.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QComboBox

from je_file_tree.gui.i18n import tr

if TYPE_CHECKING:
    from je_file_tree.gui.media_distribution import MediaDialog

_TABS = ("distribution_resolution", "distribution_band", "distribution_issues", "media_formats", "media_breakdown")
_BUTTONS = (("details", "distribution_files"), ("back", "distribution_back"), ("read", "distribution_start"),
            ("all_files", "media_survey_all"), ("inspect_file", "preview_show"), ("reveal", "review_open_folder"),
            ("export", "media_export"), ("trash", "action_trash"), ("queue_button", "queue_add"),
            ("changed", "media_changed"), ("retry", "media_retry_full"), ("cache", "media_survey_cache"),
            ("extended", "media_survey_extended"), ("close_page", "media_close_page"))


def _relabel(combo: QComboBox, label: Callable[[object], str]) -> None:
    """Rename every item by its data; the choice and its signals stay as they are."""
    combo.blockSignals(True)
    try:
        for index in range(combo.count()):
            combo.setItemText(index, label(combo.itemData(index)))
    finally:
        combo.blockSignals(False)


def _kind(value: str) -> str:
    if not value:
        return tr("largest_show_all")
    if value.startswith("flag:"):
        return tr(f"media_flag_{value.removeprefix('flag:')}")
    named = {"animated": "gallery_animation", "vector": "distribution_vector", "issues": "distribution_issues"}
    return tr(named.get(value, f"category_{value}"))


def retranslate_media(dialog: MediaDialog) -> None:
    """Change the page's captions, choices, tab titles and column titles to the current language."""
    dialog.setWindowTitle(tr("action_media_distribution"))
    for name, key in _BUTTONS:
        getattr(dialog, name).setText(tr(key))
    for index, key in enumerate(_TABS[:dialog.tabs.count()]):
        dialog.tabs.setTabText(index, tr(key))
    dialog.cache.setToolTip(tr("media_survey_cache_tip"))
    dialog.changed.setToolTip(tr("media_changed_hint"))
    dialog.export.setToolTip(tr("media_export_tip"))
    dialog.mode.setToolTip(tr("media_mode_hint"))
    dialog.close_page.setToolTip(tr("media_close_page_tip"))
    dialog.filter.setPlaceholderText(tr("media_survey_filter"))
    dialog.filter.setAccessibleName(tr("media_survey_filter"))
    _relabel(dialog.mode, lambda quick: tr("media_quick" if quick else "media_full"))
    _relabel(dialog.readers, lambda n: tr("media_survey_auto") if not n else tr("media_survey_readers", n=n))
    _relabel(dialog.kind, _kind)
    _relabel(dialog.group_by, tr)
    if dialog.worker is None and dialog.distribution is None:
        dialog.hint.setText(tr("distribution_hint"))
    for model in (dialog.resolutions, dialog.sizes, dialog.issues, dialog.formats, dialog.breakdown, dialog.files):
        model.refresh()
