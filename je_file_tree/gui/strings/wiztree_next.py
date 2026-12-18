"""Features found missing in a comparison with WizTree: tree expansion, decimal units, CSV import."""

_LABELS = {
    "action_expand_all": ("Expand all folders", "展開所有資料夾", "展开所有文件夹", "すべてのフォルダーを展開",
                          "모든 폴더 펼치기"),
    "action_expand_all_tip": (
        "Open every folder below the selected folder, or the whole tree, up to 2,000 folders",
        "展開選取資料夾（或整個樹狀清單）底下的所有資料夾，最多 2,000 個",
        "展开选中文件夹（或整个树状列表）下的所有文件夹，最多 2,000 个",
        "選択したフォルダー (またはツリー全体) の下のフォルダーをすべて展開します (最大 2,000 個)",
        "선택한 폴더(또는 트리 전체) 아래의 모든 폴더를 펼칩니다(최대 2,000개)",
    ),
    "action_collapse_all": ("Collapse all folders", "收合所有資料夾", "折叠所有文件夹",
                            "すべてのフォルダーを折りたたむ", "모든 폴더 접기"),
    "action_collapse_all_tip": ("Close every folder of the folder tree", "收合資料夾樹中的所有資料夾",
                                "折叠文件夹树中的所有文件夹", "フォルダー ツリーのフォルダーをすべて折りたたみます",
                                "폴더 트리의 모든 폴더를 접습니다"),
    "menu_expand_below": ("Expand all below", "展開底下所有資料夾", "展开下面所有文件夹", "下をすべて展開",
                          "아래 모두 펼치기"),
    "tree_expand_limited": (
        "Expanded the first {count} folders, the largest first; expand a folder below to see more.",
        "已依大小優先展開前 {count} 個資料夾；可再從底下的資料夾展開更多。",
        "已按大小优先展开前 {count} 个文件夹；可再从下面的文件夹展开更多。",
        "大きい順に最初の {count} 個のフォルダーを展開しました。さらに見るには下のフォルダーから展開してください。",
        "큰 순서로 처음 {count}개 폴더를 펼쳤습니다. 더 보려면 아래 폴더에서 펼치세요.",
    ),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
