"""Search, sorting and explicit selection in the cleanup list."""

_LABELS = {
    "list_density": ("Table spacing", "表格密度", "表格密度", "表の行間", "표 간격"),
    "density_compact": ("Compact", "緊湊", "紧凑", "狭い", "좁게"),
    "density_standard": ("Standard", "標準", "标准", "標準", "표준"),
    "density_roomy": ("Roomy", "寬鬆", "宽松", "広い", "넓게"),
    "clean_metrics": (
        "Used {used}   ·   Free {free}   ·   Suggestions {cleanup}   ·   Extra copies {copies}   ·   Issues {errors}",
        "磁碟已用 {used}   ·   可用 {free}   ·   清理建議 {cleanup}   ·   多餘副本 {copies}   ·   問題 {errors}",
        "磁盘已用 {used}   ·   可用 {free}   ·   清理建议 {cleanup}   ·   多余副本 {copies}   ·   问题 {errors}",
        "使用 {used}   ·   空き {free}   ·   候補 {cleanup}   ·   重複分 {copies}   ·   問題 {errors}",
        "사용 {used}   ·   여유 {free}   ·   정리 후보 {cleanup}   ·   중복 사본 {copies}   ·   문제 {errors}"),
    "clean_search": ("Path or rule", "搜尋路徑或規則", "搜索路径或规则", "パスや規則を検索", "경로 또는 규칙 검색"),
    "clean_all": ("All risks", "所有風險", "全部风险", "すべてのリスク", "모든 위험도"),
    "clean_deferred": ("Deferred", "稍後處理", "稍后处理", "保留中", "보류됨"),
    "clean_order_size": ("Largest first", "容量由大到小", "从大到小", "サイズの大きい順", "크기 내림차순"),
    "clean_order_date": ("Oldest first", "最舊優先", "最早优先", "古い順", "오래된 순"),
    "clean_order_risk": ("Lowest risk first", "低風險優先", "低风险优先", "低リスク順", "낮은 위험도순"),
    "clean_bulk": ("Select", "勾選", "勾选", "選択", "선택"),
    "clean_only_low": ("Only low risk", "只選低風險", "仅选低风险", "低リスクのみ", "낮은 위험도만"),
    "clean_invert": ("Invert selection", "反向選取", "反向选择", "選択を反転", "선택 반전"),
    "clean_open": ("Expand all", "全部展開", "全部展开", "すべて展開", "모두 펼치기"),
    "clean_close": ("Collapse all", "全部收合", "全部折叠", "すべて折りたたむ", "모두 접기"),
    "clean_send_all": ("Review all…", "全部送審…", "全部审核…", "すべて確認…", "모두 검토…"),
    "clean_count": ("Selected {count} · {size}", "已選 {count} 項 · {size}", "已选 {count} 项 · {size}",
                    "選択 {count} 件 · {size}", "선택 {count}개 · {size}"),
    "clean_excluded": ("View exclusions…", "查看排除項目…", "查看排除项…", "除外項目を表示…", "제외 목록 보기…"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
