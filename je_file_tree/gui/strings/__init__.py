"""Every text the window shows, one module per language (see ``je_file_tree.gui.i18n``)."""

from __future__ import annotations

from je_file_tree.gui.strings import (
    auto_next, search_next, dupe_next,
    cleanup_next, gallery_next, hidden_space, index_next, interface_next, last_results, live_next, storage_next,
    trend_next,
    layout_next,
    activity_features, automation_expansion, cleanup_tools, dashboard_features, dialog_features,
    duplicate_expansion, group_features, history_expansion, media_expansion, navigation_features,
    rule_expansion, storage_expansion, task_features,
    task_center_next, workspace_next, cleanup_rules_next, media_next, charts_next, dupe_next_34, organize_next,
    capacity_next, organize_editor, low_memory_30, leftovers_next, wiztree_next, acceptance_19_28, ui_review,
    gui_refresh, problem_report, report_page, inventory_page, content_search, put_back,
)
from je_file_tree.gui.strings.en import EN
from je_file_tree.gui.strings.ja import JA
from je_file_tree.gui.strings.ko import KO
from je_file_tree.gui.strings.zh_cn import ZH_CN
from je_file_tree.gui.strings.zh_tw import ZH_TW

STRINGS: dict[str, dict[str, str]] = {"en": EN, "zh-TW": ZH_TW, "zh-CN": ZH_CN, "ja": JA, "ko": KO}
for feature in (
    auto_next, search_next, dupe_next,
    cleanup_next, gallery_next, hidden_space, index_next, interface_next, last_results, live_next, storage_next,
    trend_next,
    layout_next,
    activity_features, automation_expansion, cleanup_tools, dashboard_features, dialog_features,
    duplicate_expansion, group_features, history_expansion, media_expansion, navigation_features,
    rule_expansion, storage_expansion, task_features,
    task_center_next, workspace_next, cleanup_rules_next, media_next, charts_next, dupe_next_34, organize_next,
    capacity_next, organize_editor, low_memory_30, leftovers_next, wiztree_next, acceptance_19_28, ui_review,
    gui_refresh, problem_report, report_page, inventory_page, content_search, put_back,
):
    for language, labels in feature.STRINGS.items():
        if STRINGS[language].keys() & labels.keys():
            raise ValueError(f"Duplicate translations in {feature.__name__}")
        STRINGS[language].update(labels)
