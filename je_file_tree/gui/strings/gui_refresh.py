"""Texts of the 2026-12-22 interface rework: the space strip, the results header and the page hints."""

_LABELS = {
    "strip_name": ("Where the space is", "空間分布", "空间分布", "容量の内訳", "공간 분포"),
    "strip_rest": ("{count} smaller entries", "其他 {count} 個較小的項目", "其他 {count} 个较小的项目",
                   "その他の小さい {count} 項目", "그 밖의 작은 항목 {count}개"),
    "strip_open": ("Click to open", "按一下即可開啟", "单击即可打开", "クリックで開く", "클릭하여 열기"),
    "nav_more": ("More pages", "更多頁面", "更多页面", "その他のページ", "더 많은 페이지"),
    "nav_more_tip": ("Pages kept out of this list. Right-click a page to show, hide or pin it.",
                     "沒有列在這裡的頁面。在頁面上按右鍵可以顯示、隱藏或釘選。",
                     "没有列在这里的页面。在页面上右键单击可以显示、隐藏或置顶。",
                     "この一覧に出ていないページです。ページを右クリックすると表示、非表示、ピン留めができます。",
                     "이 목록에 없는 페이지입니다. 페이지를 마우스 오른쪽 단추로 클릭하면 "
                     "표시, 숨김, 고정할 수 있습니다."),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
