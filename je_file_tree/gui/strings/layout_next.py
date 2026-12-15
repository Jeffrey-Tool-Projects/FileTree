"""Localized controls and feedback."""

_LABELS = {
    "layout_manage": (
        "Layouts and quick actions",
        "介面配置與快捷工具",
        "界面配置与快捷工具",
        "レイアウトとクイック操作",
        "레이아웃과 빠른 작업",
    ),
    "layout_name": (
        "Choose a layout or enter a new name",
        "選擇配置或輸入新名稱",
        "选择配置或输入新名称",
        "レイアウトを選択または新しい名前を入力",
        "레이아웃 선택 또는 새 이름 입력",
    ),
    "layout_tools": (
        "Visible quick actions and their order",
        "快捷工具的顯示與順序",
        "快捷工具的显示和顺序",
        "クイック操作の表示と順序",
        "빠른 작업 표시 및 순서",
    ),
    "layout_save": (
        "Save as new layout",
        "另存新配置",
        "另存新配置",
        "新規保存",
        "새 레이아웃 저장",
    ),
    "layout_load": (
        "Apply layout",
        "套用配置",
        "应用配置",
        "適用",
        "적용",
    ),
    "layout_remove": (
        "Remove layout",
        "移除配置",
        "移除配置",
        "削除",
        "삭제",
    ),
    "layout_limit": (
        "Use a unique name. Up to 12 layouts.",
        "請使用不同名稱，最多 12 組。",
        "请使用不同名称，最多 12 组。",
        "重複しない名前で最大12件保存できます。",
        "중복되지 않는 이름으로 최대 12개까지 저장할 수 있습니다.",
    ),
    "layout_default": (
        "Restore automatic toolbar",
        "還原自動工具列",
        "还原自动工具栏",
        "自動ツールバーに戻す",
        "자동 도구 모음 복원",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
