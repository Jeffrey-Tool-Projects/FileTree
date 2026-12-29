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
    "clean_manual": ("Check first", "需仔細確認", "需仔细确认", "要確認", "확인 필요"),
    "clean_rebuild": ("Rebuild or download", "需重建或下載", "需重建或下载", "再生成・再取得", "재생성 또는 다운로드"),
    "clean_protected": ("Protected", "受保護", "受保护", "保護対象", "보호됨"),
    "clean_deferred": ("Deferred", "稍後處理", "稍后处理", "保留中", "보류됨"),
    "clean_minimum": (
        "Minimum logical size per entry", "每個項目的最小邏輯大小", "每个项目的最小逻辑大小",
        "項目ごとの最小論理サイズ", "항목별 최소 논리 크기"),
    "clean_at_least": ("≥ {size}",) * 5,
    "clean_matches": (
        "Showing {count} · {size} logical size. Review to estimate space savings.",
        "符合 {count} 項，邏輯大小 {size}。請送審以估算可釋放的空間。",
        "符合条件的有 {count} 项，逻辑大小 {size}。请提交审核以估算可释放的空间。",
        "該当 {count} 件、論理サイズ {size}。確認画面で空き容量の見積もりを表示します。",
        "일치하는 항목 {count}개 · 논리 크기 {size}. 검토 화면에서 확보할 수 있는 공간을 확인하세요."),
    "clean_inspection": (
        "Showing {count} · {size} logical size · View only",
        "符合 {count} 項，邏輯大小 {size}，僅供查看。", "符合条件的有 {count} 项，逻辑大小 {size}，仅供查看。",
        "該当 {count} 件、論理サイズ {size}。閲覧のみ。", "일치하는 항목 {count}개 · 논리 크기 {size} · 보기 전용"),
    "clean_no_matches": (
        "No matches. Try resetting the filters.", "沒有符合條件的項目。請重設篩選條件。",
        "没有符合条件的项目。请尝试重置筛选条件。", "該当する項目がありません。絞り込みをリセットしてください。",
        "일치하는 항목이 없습니다. 필터를 초기화해 보세요."),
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
