"""Named background plans, local condition checks and opt-in reports."""

_LABELS = {
    "plans_priority": ("Schedule priority", "排程優先順序", "计划优先级", "予定の優先度", "일정 우선순위"),
    "plans_priority_high": ("High", "高", "高", "高", "높음"),
    "plans_priority_normal": ("Normal", "一般", "普通", "標準", "보통"),
    "plans_priority_low": ("Low", "低", "低", "低", "낮음"),
    "background_mount_alerts": (
        "Notify when a volume is mounted", "掛載新磁碟時通知我", "挂载新磁盘时通知我",
        "ボリュームのマウント時に通知する", "볼륨이 마운트되면 알림"),
    "background_mounted": (
        "Volume mounted · {detail}", "已掛載磁碟 · {detail}", "已挂载磁盘 · {detail}",
        "マウント済み · {detail}", "볼륨 마운트됨 · {detail}"),
    "plans_import": ("Import schedules…", "匯入排程…", "导入计划…", "予定を読み込む…", "일정 가져오기…"),
    "plans_export": ("Export schedules…", "匯出排程…", "导出计划…", "予定を書き出す…", "일정 내보내기…"),
    "plans_main": ("Primary schedule", "主要排程", "主要计划", "メインの予定", "기본 일정"),
    "plans_active": ("Enabled", "已啟用", "已启用", "有効", "사용"),
    "plans_inactive": ("Disabled", "已停用", "已停用", "無効", "사용 안 함"),
    "plans_load": ("Replace draft", "取代表單內容", "替换表单内容", "下書きを置換", "초안 교체"),
    "plans_invalid": (
        "Choose a valid schedule JSON file up to 64 KiB.", "請選擇不超過 64 KiB 的有效排程 JSON 檔。",
        "请选择不超过 64 KiB 的有效计划 JSON 文件。", "64 KiB 以下の有効な予定 JSON を選択してください。",
        "64 KiB 이하의 올바른 일정 JSON 파일을 선택하세요."),
    "plans_privacy": (
        "The file includes folder paths, conditions and schedule-specific rules.",
        "檔案包含資料夾路徑、執行條件與排程專屬規則。", "文件包含文件夹路径、执行条件和计划专属规则。",
        "ファイルにはフォルダーのパス、実行条件、予定ごとのルールが含まれます。",
        "파일에 폴더 경로, 실행 조건 및 일정별 규칙이 포함됩니다."),
    "plans_review": (
        "Check the paths and conditions. This replaces all schedules and the shared space threshold in the form. "
        "Monitoring, login startup and notice history stay unchanged. Save the main dialog to apply.",
        "請核對路徑與條件。匯入將取代表單中的所有排程及共用空間門檻，保留本機監視、登入啟動和通知紀錄設定。"
        "在主設定視窗按確定後才會生效。",
        "请核对路径与条件。导入将替换表单中的所有计划及共享空间阈值，保留本机监控、登录启动和通知记录设置。"
        "在主设置窗口确定后才生效。",
        "パスと条件を確認してください。全予定と共通しきい値を置換します。監視、ログイン時の起動、通知履歴設定は"
        "変わりません。設定画面で保存すると適用されます。",
        "경로와 조건을 확인하세요. 양식의 모든 일정과 공통 임계값을 교체합니다. 모니터링, 로그인 시 시작 및 알림 기록 "
        "설정은 유지됩니다. 설정 화면에서 저장하면 적용됩니다."),

    "auto_plan_title": (
        "Scheduled scan",
        "排程掃描",
        "计划扫描",
        "スケジュールスキャン",
        "예약 검사",
    ),
    "auto_plan_enable": (
        "Enable this schedule",
        "啟用這組排程",
        "启用此计划",
        "この予定を有効化",
        "이 일정 사용",
    ),
    "auto_name": (
        "Schedule name",
        "排程名稱",
        "计划名称",
        "予定名",
        "일정 이름",
    ),
    "auto_name_required": (
        "Enter a schedule name.",
        "請填寫排程名稱。",
        "请填写计划名称。",
        "予定名を入力してください。",
        "일정 이름을 입력하세요.",
    ),
    "auto_start": (
        "Allowed from (local time)",
        "允許開始（當地時間）",
        "允许开始（本地时间）",
        "開始時刻（現地時間）",
        "시작 시간(현지)",
    ),
    "auto_end": (
        "Until (equal times allow all day)",
        "結束時間（相同則不限時段）",
        "结束时间（相同则不限时段）",
        "終了時刻（同じ場合は終日）",
        "종료 시간(같으면 종일)",
    ),
    "auto_cpu": (
        "Defer at CPU % (0 disables)",
        "CPU 使用率達此百分比時延後（0 關閉）",
        "CPU 使用率达到此百分比时推迟（0 关闭）",
        "CPU 使用率 % 以上で延期（0 は無効）",
        "CPU 사용률 % 이상이면 연기(0 해제)",
    ),
    "auto_disk": (
        "Defer at disk activity % (0 disables)",
        "磁碟忙碌率達此百分比時延後（0 關閉）",
        "磁盘繁忙率达到此百分比时推迟（0 关闭）",
        "ディスク稼働率 % 以上で延期（0 は無効）",
        "디스크 사용률 % 이상이면 연기(0 해제)",
    ),
    "auto_fullscreen": (
        "Defer during full-screen apps or games (Windows)",
        "全螢幕應用程式或遊戲執行時延後（Windows）",
        "全屏应用或游戏运行时推迟（Windows）",
        "全画面アプリやゲーム中は延期（Windows）",
        "전체 화면 앱이나 게임 실행 시 연기(Windows)",
    ),
    "auto_conditions": (
        "Windows and Linux support CPU and disk checks. "
        "Scans wait if a check is unavailable. Time windows can span midnight.",
        "Windows 與 Linux 支援 CPU 和磁碟檢查。無法確認條件時會延後掃描。可設定跨日時段。",
        "Windows 和 Linux 支持 CPU 和磁盘检查。无法确认条件时推迟扫描。可设置跨天时段。",
        "CPU とディスクの確認は Windows と Linux に対応します。"
        "確認できない場合は延期します。日付をまたぐ設定も可能です。",
        "Windows와 Linux에서 CPU 및 디스크를 확인합니다. "
        "확인할 수 없으면 검사를 연기합니다. 자정을 넘는 시간도 설정할 수 있습니다.",
    ),
    "auto_files": (
        "Save latest HTML and CSV per folder. Files contain paths and remain after disabling.",
        "每個資料夾自動儲存最新 HTML 和 CSV。檔案含路徑，停用後仍保留。",
        "每个文件夹自动保存最新 HTML 和 CSV。文件含路径，停用后仍保留。",
        "各フォルダーの最新 HTML と CSV を保存します。パスを含むファイルは無効化後も残ります。",
        "폴더별 최신 HTML과 CSV를 저장합니다. 경로가 포함된 파일은 해제 후에도 남습니다.",
    ),
    "auto_remember": (
        "Keep up to 200 notifications with paths on this device",
        "在此裝置保留最近 200 筆通知（含路徑）",
        "在此设备保留最近 200 条通知（含路径）",
        "この端末にパスを含む通知を最大 200 件保存",
        "이 기기에 경로 포함 알림 최대 200개 보관",
    ),
    "auto_shared": (
        "Use shared rules",
        "改用共用規則",
        "改用共享规则",
        "共通ルールに戻す",
        "공통 규칙 사용",
    ),
    "auto_policy": (
        "Load rules from JSON",
        "載入 JSON 規則",
        "加载 JSON 规则",
        "JSON からルールを読込",
        "JSON 규칙 불러오기",
    ),
    "auto_policy_saved": (
        "Using rules saved with this schedule",
        "使用此排程專屬規則",
        "使用此计划专属规则",
        "この予定専用のルール",
        "일정별 규칙 적용 중",
    ),
    "auto_policy_shared": (
        "Using shared rules",
        "使用共用規則",
        "使用共享规则",
        "共通ルールを使用中",
        "공통 규칙 적용 중",
    ),
    "auto_policy_invalid": (
        "Choose a valid policy with built-in rules only.",
        "請選擇僅含內建規則的有效政策。",
        "请选择仅含内置规则的有效策略。",
        "組み込みルールのみの有効な設定を選んでください。",
        "기본 규칙만 포함하는 유효한 정책을 선택하세요.",
    ),
    "auto_additional": (
        "Additional schedules (up to 7)",
        "其他排程（最多 7 組）",
        "其他计划（最多 7 组）",
        "追加の予定（最大 7 件）",
        "추가 일정(최대 7개)",
    ),
    "auto_add": (
        "Add schedule",
        "新增排程",
        "新增计划",
        "予定を追加",
        "일정 추가",
    ),
    "auto_edit": (
        "Edit schedule",
        "編輯排程",
        "编辑计划",
        "予定を編集",
        "일정 편집",
    ),
    "auto_remove": (
        "Remove schedule",
        "移除排程",
        "移除计划",
        "予定を削除",
        "일정 제거",
    ),
    "auto_primary": (
        "Main schedule · Up to 32 folders across all schedules",
        "主要排程 · 所有排程合計最多 32 個資料夾",
        "主要计划 · 所有计划合计最多 32 个文件夹",
        "メインの予定 · 全予定で最大 32 フォルダー",
        "기본 일정 · 모든 일정에서 폴더 최대 32개",
    ),
    "auto_default": (
        "Main",
        "主要排程",
        "主要计划",
        "メイン",
        "기본",
    ),
    "auto_clear": (
        "Clear notifications",
        "清除通知",
        "清除通知",
        "通知を消去",
        "알림 지우기",
    ),
    "auto_clear_prompt": (
        "Clear all current and saved notifications?",
        "清除目前及已儲存的所有通知嗎？",
        "清除当前及已保存的所有通知吗？",
        "現在と保存済みの通知をすべて消去しますか？",
        "현재 및 저장된 알림을 모두 지울까요?",
    ),
    "auto_report_path": (
        "Report folder · {path}",
        "報告資料夾 · {path}",
        "报告文件夹 · {path}",
        "レポートフォルダー · {path}",
        "보고서 폴더 · {path}",
    ),
    "automation_window_wait": (
        "Waiting for the next allowed time",
        "等待下一個允許時段",
        "等待下一个允许时段",
        "次の許可時間まで待機中",
        "허용 시간 대기 중",
    ),
    "automation_fullscreen_wait": (
        "Waiting for full-screen mode to end",
        "等待結束全螢幕模式",
        "等待结束全屏模式",
        "全画面モードの終了を待機中",
        "전체 화면 모드 종료 대기 중",
    ),
    "automation_cpu_wait": (
        "Waiting for lower CPU usage",
        "等待 CPU 使用率下降",
        "等待 CPU 使用率下降",
        "CPU 負荷の低下を待機中",
        "CPU 사용률 감소 대기 중",
    ),
    "automation_disk_wait": (
        "Waiting for lower disk activity",
        "等待磁碟活動減少",
        "等待磁盘活动减少",
        "ディスク負荷の低下を待機中",
        "디스크 활동 감소 대기 중",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
