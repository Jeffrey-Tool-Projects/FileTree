"""Media analysis controls and progress."""

_LABELS = {
    "media_survey_cache": (
        "Reuse verified headers", "沿用已驗證檔頭", "复用已验证的文件头",
        "確認済みヘッダーを再利用", "확인된 헤더 재사용"),
    "media_survey_cache_tip": (
        "Keep metadata in memory until FileTree closes. Turn off to read the headers again.",
        "僅在 FileTree 開啟期間將中繼資料保留在記憶體。取消勾選可重新讀取檔頭。",
        "仅在 FileTree 运行时将元数据保留在内存中。取消勾选可重新读取文件头。",
        "メタデータは FileTree の終了までメモリに保存されます。オフにすると再読み込みします。",
        "FileTree를 종료할 때까지 메타데이터를 메모리에 보관합니다. 해제하면 헤더를 다시 읽습니다."),
    "media_survey_auto": (
        "Readers · automatic", "讀取執行緒 · 自動", "读取线程 · 自动", "読み取り数 · 自動", "읽기 스레드 · 자동"),
    "media_survey_readers": (
        "Readers · {n}", "讀取執行緒 · {n}", "读取线程 · {n}", "読み取り数 · {n}", "읽기 스레드 · {n}"),
    "media_survey_extended": (
        "Allow 15 s per FFprobe retry", "FFprobe 每次重試延長至 15 秒", "FFprobe 每次重试延长至 15 秒",
        "FFprobe 再試行を 1 件 15 秒に延長", "FFprobe 재시도 시 각 15초 허용"),
    "media_survey_stats": (
        "{threads} readers · {cached} cached · {time}", "{threads} 個讀取執行緒 · 沿用 {cached} 筆快取 · {time}",
        "{threads} 个读取线程 · 复用 {cached} 条缓存 · {time}", "読み取り {threads} · キャッシュ {cached} 件 · {time}",
        "읽기 스레드 {threads}개 · 캐시 {cached}개 · {time}"),
    "media_survey_eta": (
        "{done}/{total} · about {eta} left", "{done}/{total} · 預計剩餘 {eta}", "{done}/{total} · 预计剩余 {eta}",
        "{done}/{total} · 残り約 {eta}", "{done}/{total} · 약 {eta} 남음"),
    "media_survey_speed": (
        "{files} files · {rate}/s · {time}", "{files} 個檔案 · 每秒 {rate} 個 · {time}",
        "{files} 个文件 · 每秒 {rate} 个 · {time}", "{files} 件 · 毎秒 {rate} 件 · {time}",
        "파일 {files}개 · 초당 {rate}개 · {time}"),
    "media_survey_all": (
        "All counted files", "所有已計入檔案", "所有已计入文件", "集計した全ファイル", "집계된 모든 파일"),
    "media_survey_filter": (
        "Filter by path, format, codec or resolution", "依路徑、格式、編碼或解析度篩選",
        "按路径、格式、编码或分辨率筛选", "パス、形式、コーデック、解像度で絞り込み",
        "경로, 형식, 코덱 또는 해상도로 필터링"),
    "media_survey_kind": ("Media type", "媒體類型", "媒体类型", "メディアの種類", "미디어 유형"),
    "media_survey_format": ("Format", "格式", "格式", "形式", "형식"),
    "media_survey_duration": ("Duration", "影片長度", "视频时长", "再生時間", "재생 시간"),
    "media_survey_codec": ("Codec", "編碼格式", "编码格式", "コーデック", "코덱"),
    "media_survey_no_video_preview": (
        "No frame available. Video previews need FFmpeg and a readable keyframe near the start.",
        "無法顯示影格。影片預覽需要 FFmpeg，且開頭須有可讀取的關鍵影格。",
        "无法显示画面。视频预览需要 FFmpeg 且开头须有可读取的关键帧。",
        "プレビューには FFmpeg と冒頭の読み取り可能なキーフレームが必要です。",
        "동영상 미리보기에는 FFmpeg와 시작 부분의 읽을 수 있는 키프레임이 필요합니다."),
}

STRINGS = {code: {key: values[index] for key, values in _LABELS.items()}
           for index, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
