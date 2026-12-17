"""Live update and task controls."""

_LABELS = {
    "action_tasks": ("Background tasks…", "背景工作…", "后台任务…", "バックグラウンド処理…", "백그라운드 작업…"),
    "action_tasks_tip": ("Manage this tab’s tasks and live updates", "管理此分頁的工作與跟隨變更",
                         "管理此标签页的任务和实时更新", "このタブの処理と更新を管理", "이 탭의 작업 및 업데이트 관리"),
    "watch_mode_live": ("Live", "即時", "实时", "リアルタイム", "실시간"),
    "watch_mode_balanced": ("Balanced", "平衡", "均衡", "バランス", "균형"),
    "watch_mode_economy": ("Power saving", "節能", "节能", "省電力", "절전"),
    "watch_mode_manual": ("Manual", "手動", "手动", "手動", "수동"),
    "watch_mode_paused": ("Paused", "暫停", "已暂停", "一時停止中", "일시 정지"),
    "watch_queued": ("{count} pending scopes", "{count} 個範圍待更新", "{count} 个范围待更新",
                     "更新待ち {count} 件", "업데이트 대기 {count}개"),
    "watch_apply": ("Apply changes", "套用變更", "应用更改", "変更を適用", "변경 적용"),
    "task_scan": ("Folder scan", "資料夾掃描", "文件夹扫描", "フォルダースキャン", "폴더 스캔"),
    "task_idle": ("Idle", "閒置", "空闲", "待機中", "유휴"),
    "task_wait": ("Queued", "排隊中", "排队中", "順番待ち", "대기 중"),
    "task_rate": ("{rate} entries/s", "每秒 {rate} 項", "每秒 {rate} 项", "毎秒 {rate} 件", "초당 {rate}개"),
    "task_analyse": ("Reanalyse", "重新分析", "重新分析", "再分析", "다시 분석"),
    "task_failure": ("Analysis failed · {reason}", "分析失敗 · {reason}", "分析失败 · {reason}",
                     "分析失敗 · {reason}", "분석 실패 · {reason}"),
    "task_cancelled": ("Analysis stopped. Reanalyse to get suggestions.", "分析已停止，請重新分析以取得最新建議。",
                       "分析已停止，请重新分析获取最新建议。", "分析を停止しました。再分析してください。",
                       "분석이 중지되었습니다. 다시 분석하세요."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
