"""Calendar, eligibility and reporting controls for scheduled scans."""

_LABELS = {
    "automation_schedule": ("Schedule", "排程", "计划", "スケジュール", "일정"),
    "automation_interval": ("Every N hours", "每隔幾小時", "每隔几小时", "時間間隔", "시간 간격"),
    "automation_daily": ("Daily", "每天", "每天", "毎日", "매일"),
    "automation_weekly": ("Weekly", "每週", "每周", "毎週", "매주"),
    "automation_monthly": ("Monthly", "每月", "每月", "毎月", "매월"),
    "automation_time": ("Local time", "本機時間", "本地时间", "現地時間", "현지 시간"),
    "automation_weekday": ("Day of week", "星期", "星期", "曜日", "요일"),
    "automation_monthday": (
        "Day of month (use the last day in shorter months)", "每月幾日（當月天數不足時改用月底）",
        "每月几日（当月天数不足时使用月底）", "日付（該当日がない月は月末）", "날짜 (짧은 달은 말일 적용)"),
    "automation_idle": (
        "Require system idle time (minutes, 0 = off)", "系統閒置幾分鐘後才掃描（0 表示關閉）",
        "系统空闲几分钟后才扫描（0 表示关闭）", "システムの待機時間（分、0 で無効）",
        "시스템 유휴 시간 (분, 0은 사용 안 함)"),
    "automation_cleanup": (
        "Alert at suggested logical size (MiB, 0 = off)", "清理建議邏輯大小達到此值時提醒（MiB，0 表示關閉）",
        "清理建议逻辑大小达到此值时提醒（MiB，0 表示关闭）", "整理候補の論理サイズ通知（MiB、0 で無効）",
        "정리 제안 논리 크기 알림 (MiB, 0은 사용 안 함)"),
    "automation_battery": (
        "Wait for external power before reading folders", "使用外接電源時才讀取資料夾",
        "仅在使用外接电源时读取文件夹", "外部電源があるときだけフォルダーを読み取る",
        "외부 전원이 연결된 경우에만 폴더 읽기"),
    "automation_budgets": (
        "Notify when a folder exceeds its budget", "資料夾超出容量預算時通知", "文件夹超出容量预算时通知",
        "フォルダーの容量上限を超えたら通知", "폴더 예산 초과 시 알림"),
    "automation_save": (
        "Keep the latest report per folder in Notifications. Clearing this option removes these summaries.",
        "在通知中保留每個資料夾的最新報表。取消勾選會移除這些摘要。",
        "在通知中保留每个文件夹的最新报表。取消选中会移除这些摘要。",
        "通知にフォルダーごとの最新レポートを保存します。オフにすると要約を削除します。",
        "알림에 폴더별 최신 보고서를 저장합니다. 해제하면 이 요약을 삭제합니다."),
    "automation_battery_wait": ("Waiting for external power", "等待外接電源", "等待外接电源",
                                "外部電源を待機中", "외부 전원 대기 중"),
    "automation_power_unknown": ("Waiting for a known power source", "等待確認電源狀態", "等待确认电源状态",
                                 "電源状態の確認待ち", "전원 상태 확인 대기 중"),
    "automation_idle_unknown": ("Waiting for idle time information", "等待確認系統閒置時間", "等待确认系统空闲时间",
                                "待機時間の確認待ち", "유휴 시간 확인 대기 중"),
    "automation_idle_wait": ("Waiting for the system to be idle", "等待系統閒置", "等待系统空闲",
                             "システムの待機を待っています", "시스템 유휴 상태 대기 중"),
    "automation_probe_failed": ("Waiting for power or idle information", "等待電源或閒置資訊",
                                "等待电源或空闲信息", "電源または待機情報の確認待ち", "전원 또는 유휴 정보 대기 중"),
    "automation_budget_count": ("{count} folders exceeded their budgets", "{count} 個資料夾超出預算",
                                "{count} 个文件夹超出预算", "容量上限を超えたフォルダー {count} 件",
                                "폴더 {count}개 예산 초과"),
    "automation_over_budget": ("Over budget · {detail}", "超出預算 · {detail}", "超出预算 · {detail}",
                               "容量上限超過 · {detail}", "예산 초과 · {detail}"),
    "automation_cleanup_alert": (
        "Suggested logical size reached the alert limit · {detail}", "清理建議邏輯大小達提醒門檻 · {detail}",
        "清理建议逻辑大小达到提醒阈值 · {detail}", "整理候補が通知のしきい値に達しました · {detail}",
        "정리 제안 크기 알림 기준 도달 · {detail}"),
    "automation_reports": ("Scheduled reports", "排程報表", "计划报表", "定期レポート", "예약 보고서"),
    "automation_coverage": ("Coverage", "掃描範圍", "扫描范围", "スキャン範囲", "스캔 범위"),
    "automation_partial": ("Partial", "不完整", "不完整", "一部", "부분"),
    "automation_complete": ("Complete", "完整", "完整", "完了", "완료"),
    "automation_count": ("Suggestions", "清理建議數", "清理建议数", "整理候補数", "정리 제안 수"),
    "automation_bytes": ("Suggested logical size", "建議項目邏輯大小", "建议项目逻辑大小",
                         "整理候補の論理サイズ", "정리 제안 논리 크기"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
