"""Progress at a known work boundary, never an invented percentage for a whole scan."""

_LABELS = {
    "live_queue": ("All tabs · analyses {active}/{limit} · queued {waiting}",
                   "全部分頁 · 分析中 {active}/{limit} · 排隊 {waiting}",
                   "全部标签页 · 分析中 {active}/{limit} · 排队 {waiting}",
                   "全タブ · 分析中 {active}/{limit} · 待機中 {waiting}",
                   "모든 탭 · 분석 중 {active}/{limit} · 대기 {waiting}"),
    "live_limit": ("Up to {count} readers", "最多 {count} 個讀取執行緒", "最多 {count} 个读取线程",
                   "読み取り最大 {count} スレッド", "읽기 스레드 최대 {count}개"),
    "live_index": ("Folders indexed {done}/{total}", "已建立索引的資料夾 {done}/{total}",
                   "已建立索引的文件夹 {done}/{total}", "索引済みフォルダー {done}/{total}",
                   "색인된 폴더 {done}/{total}"),
    "live_phase": ("Current pass", "本輪讀取", "本轮读取", "今回の読み取り", "현재 읽기"),
    "live_update": ("Refreshing folders {done}/{total}", "正在更新資料夾 {done}/{total}",
                    "正在更新文件夹 {done}/{total}", "フォルダー更新中 {done}/{total}",
                    "폴더 업데이트 중 {done}/{total}"),
    "live_rate": ("{size}/s", "每秒 {size}", "每秒 {size}", "{size}/秒", "{size}/초"),
    "live_paused": ("Pause requested", "已要求暫停", "已请求暂停", "一時停止を要求", "일시 정지 요청됨"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
