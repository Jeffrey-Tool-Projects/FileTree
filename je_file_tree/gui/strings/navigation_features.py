"""Labels for the navigation rail and command favourites."""

STRINGS = {
    "en": {"rail_expand": "Expand navigation", "rail_fold": "Collapse navigation", "rail_tree": "Folder tree",
           "pin_action": "Pin command", "unpin_action": "Unpin command"},
    "zh-TW": {"rail_expand": "展開導覽列", "rail_fold": "收合導覽列", "rail_tree": "資料夾樹",
              "pin_action": "釘選指令", "unpin_action": "取消釘選指令"},
    "zh-CN": {"rail_expand": "展开导航栏", "rail_fold": "收起导航栏", "rail_tree": "文件夹树",
              "pin_action": "固定命令", "unpin_action": "取消固定命令"},
    "ja": {"rail_expand": "ナビゲーションを展開", "rail_fold": "ナビゲーションを折りたたむ",
           "rail_tree": "フォルダーツリー",
           "pin_action": "コマンドを固定", "unpin_action": "固定を解除"},
    "ko": {"rail_expand": "탐색 메뉴 펼치기", "rail_fold": "탐색 메뉴 접기", "rail_tree": "폴더 트리",
           "pin_action": "명령 고정", "unpin_action": "명령 고정 해제"},
}

for language, label in zip(("en", "zh-TW", "zh-CN", "ja", "ko"), (
        "Animate sidebar and page changes", "導覽列與切頁動畫", "导航栏和切页动画",
        "ナビゲーションとページの切り替えアニメーション", "탐색 메뉴 및 페이지 전환 애니메이션"), strict=True):
    STRINGS[language]["rail_motion"] = label

for language, label in zip(("en", "zh-TW", "zh-CN", "ja", "ko"), (
        "Auto (window size)", "自動（依視窗大小）", "自动（按窗口大小）",
        "自動（ウィンドウに合わせる）", "자동(창 크기에 맞춤)"), strict=True):
    STRINGS[language]["text_size_auto"] = label

for language, label in zip(("en", "zh-TW", "zh-CN", "ja", "ko"), (
        "Smart cleanup", "智慧清理", "智能清理", "スマートクリーンアップ", "스마트 정리"), strict=True):
    STRINGS[language]["smart_cleanup"] = label
