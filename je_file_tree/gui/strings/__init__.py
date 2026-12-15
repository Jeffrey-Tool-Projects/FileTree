"""Every text the window shows, one module per language (see ``je_file_tree.gui.i18n``)."""

from __future__ import annotations

from je_file_tree.gui.strings import (
    history_expansion,
    storage_expansion,
    duplicate_expansion, media_expansion, cleanup_tools,
    rule_expansion,
    activity_features, dashboard_features, dialog_features, group_features, navigation_features, task_features,
)
from je_file_tree.gui.strings.en import EN
from je_file_tree.gui.strings.ja import JA
from je_file_tree.gui.strings.ko import KO
from je_file_tree.gui.strings.zh_cn import ZH_CN
from je_file_tree.gui.strings.zh_tw import ZH_TW

STRINGS: dict[str, dict[str, str]] = {"en": EN, "zh-TW": ZH_TW, "zh-CN": ZH_CN, "ja": JA, "ko": KO}
for feature in (history_expansion,
                storage_expansion,
                duplicate_expansion, media_expansion, cleanup_tools,
                rule_expansion,
                activity_features, navigation_features, dashboard_features, dialog_features, group_features,
                task_features):
    for language, labels in feature.STRINGS.items():
        if STRINGS[language].keys() & labels.keys():
            raise ValueError(f"Duplicate translations in {feature.__name__}")
        STRINGS[language].update(labels)
