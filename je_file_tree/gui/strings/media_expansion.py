"""Media analysis controls and progress."""

_LABELS = {
    "media_changed": ("Refresh changed files", "重新讀取已變更檔案", "重新读取已更改文件",
                      "変更されたファイルを再確認", "변경된 파일 다시 읽기"),
    "media_changed_hint": (
        "Refresh the affected folders and reopen these results. Only changed media need new header checks.",
        "更新受影響的資料夾，再開啟這份清單。只重新檢查已變更的媒體檔頭。",
        "更新受影响的文件夹，重新打开此列表。只重新检查已更改的媒体文件头。",
        "対象フォルダーを更新して結果を再表示します。変更されたメディアのヘッダーだけを再確認します。",
        "관련 폴더를 갱신하고 결과를 다시 엽니다. 변경된 미디어의 헤더만 다시 확인합니다."),
    "media_mode": ("Video reading mode", "影片讀取模式", "视频读取模式", "動画の読み取りモード", "동영상 읽기 모드"),
    "media_full": ("Full", "完整讀取", "完整读取", "完全読み取り", "전체 읽기"),
    "media_quick": ("Quick", "快速讀取", "快速读取", "高速読み取り", "빠른 읽기"),
    "media_mode_hint": (
        "Quick uses verified cache entries and built-in headers. Full can also use FFprobe for missing dimensions.",
        "快速讀取使用已驗證快取與內建檔頭解析。完整讀取可再用 FFprobe 補查缺少的影片尺寸。",
        "快速读取使用已验证缓存和内置文件头解析。完整读取还可用 FFprobe 补查缺失的视频尺寸。",
        "高速では検証済みのキャッシュと内蔵解析を使います。完全では不明な動画サイズを FFprobe でも確認します。",
        "빠른 읽기는 검증된 캐시와 내장 분석기를 사용합니다. 전체 읽기는 FFprobe로 동영상 크기도 확인합니다."),
    "media_retry_full": ("Retry unresolved in full", "完整重試未解析項目", "完整重试未解析项",
                         "未解決項目を完全読み取り", "미확인 항목 전체 읽기"),
    "distribution_reason_deferred": (
        "Quick mode skipped FFprobe. Retry in full to check the video dimensions.",
        "快速讀取已略過 FFprobe，可完整重試以確認影片尺寸。",
        "快速读取已跳过 FFprobe，可完整重试以确认视频尺寸。",
        "高速読み取りでは FFprobe を省略しました。完全読み取りで動画サイズを確認できます。",
        "빠른 읽기에서 FFprobe를 건너뛰었습니다. 전체 읽기로 동영상 크기를 확인하세요."),
    "media_group_hint": (
        "Folder totals cover direct files only. Camera and capture date read photo tags on demand. "
        "Files that changed or cannot be opened are skipped during tag checks.",
        "資料夾只統計直屬檔案。選擇相機或拍攝日期時才會讀取照片標籤，並略過已變更或無法開啟的檔案。",
        "文件夹仅统计直属文件。仅在选择相机或拍摄日期时读取照片标签，并跳过已更改或无法打开的文件。",
        "フォルダーは直下のファイルのみ集計します。カメラと撮影日の選択時に写真のタグを読み、"
        "変更済みまたは開けないファイルを除外します。",
        "폴더 바로 아래의 파일만 집계합니다. 카메라 또는 촬영일을 선택할 때만 사진 태그를 읽으며 "
        "변경되었거나 열 수 없는 파일은 건너뜁니다."),
    "media_breakdown": ("Group by", "分類瀏覽", "分类浏览", "グループ別", "그룹별"),
    "media_group_running": ("Grouping files…", "正在分類檔案…", "正在对文件分类…", "分類中…", "분류 중…"),
    "media_group_summary": ("{count} groups · {size}", "{count} 組 · {size}", "{count} 组 · {size}",
                            "{count} グループ · {size}", "{count}개 그룹 · {size}"),
    "media_formats": ("By format", "格式統計", "格式统计", "形式別", "형식별"),
    "media_rate": ("Success rate", "成功率", "成功率", "成功率", "성공률"),
    "media_attempts": ("Read / attempted", "成功／嘗試", "成功／尝试", "成功／試行", "성공 / 시도"),
    "media_hits": ("Cache hits", "快取命中", "缓存命中", "キャッシュヒット", "캐시 적중"),
    "media_time": ("Total work (ms)", "累計耗時（毫秒）", "累计耗时（毫秒）", "累積時間 (ms)", "누적 시간(ms)"),
    "media_format_hint": (
        "Open a format for file results. Vectors count as successful. Skips and shared links are excluded "
        "from the rate. Times sum each file’s latest check, including concurrent work.",
        "開啟格式可查看逐檔結果。向量圖算成功，略過與共用硬連結不列入成功率。耗時加總各檔案最近一次檢查，包含並行工作。",
        "打开格式可查看逐个文件的结果。矢量图算成功，跳过和共享硬链接不计入成功率。耗时累加每个文件最近一次检查，包含并行工作。",
        "形式を開くと各ファイルの結果が表示されます。ベクターは成功、スキップと共有リンクは集計対象外です。"
        "時間は並列処理を含む各ファイルの最終確認時間の合計です。",
        "형식을 열면 파일별 결과가 표시됩니다. 벡터는 성공에 포함되며 건너뛴 파일과 공유 링크는 성공률에서 제외됩니다. "
        "시간은 병렬 작업을 포함한 각 파일의 마지막 검사 시간 합계입니다."),
    "media_survey_cache": (
        "Reuse verified headers", "沿用已驗證檔頭", "复用已验证的文件头",
        "確認済みヘッダーを再利用", "확인된 헤더 재사용"),
    "media_survey_cache_tip": (
        "Reuse memory and optional local index entries. Turn off to read the headers again.",
        "沿用記憶體與已啟用的本機索引。取消勾選可重新讀取檔頭。",
        "复用内存和已启用的本地索引。取消勾选可重新读取文件头。",
        "メモリと有効なローカル索引を利用します。オフにすると再読み込みします。",
        "메모리와 활성화된 로컬 색인을 사용합니다. 해제하면 헤더를 다시 읽습니다."),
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
