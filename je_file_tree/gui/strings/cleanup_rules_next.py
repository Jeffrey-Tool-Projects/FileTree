"""Clean-up 3.0: Telegram caches, inventory-only Resolve and Dropbox folders, and suggestion filters."""

_LABELS = {
    "chat_media": ("LINE chat pictures and files (may not download again)", "LINE 聊天圖片與檔案（可能無法再次下載）",
                   "LINE 聊天图片与文件（可能无法再次下载）",
                   "LINE のトーク画像とファイル（再ダウンロードできない場合あり）",
                   "LINE 대화 사진과 파일(다시 받지 못할 수 있음)"),
    "old_version": ("Previous program version kept by the updater", "更新程式保留的舊版程式",
                    "更新程序保留的旧版程序", "アップデーターが残した前のバージョン",
                    "업데이트 프로그램이 남긴 이전 버전"),
    "cache_render": ("Resolve render cache (review yourself)", "Resolve 算繪快取（請自行確認）",
                     "Resolve 渲染缓存（请自行确认）", "Resolve のレンダーキャッシュ（自分で確認）",
                     "Resolve 렌더 캐시(직접 확인)"),
    "sync_retained": ("Dropbox kept copies (may be the only local copy)", "Dropbox 保留副本（可能是唯一本機副本）",
                      "Dropbox 保留副本（可能是唯一本地副本）", "Dropbox の保持コピー（唯一のローカルコピーの可能性）",
                      "Dropbox 보관 사본(유일한 로컬 사본일 수 있음)"),
    "cleanup_chat_caches": ("Telegram Desktop caches", "Telegram 桌面版快取", "Telegram 桌面版缓存",
                            "Telegram Desktop のキャッシュ", "Telegram Desktop 캐시"),
    "cleanup_chat_caches_tip": (
        "Only tdata/user_data cache and media_cache folders holding the cache database and nothing else. Quit "
        "Telegram first; the account keys in tdata are never listed.",
        "只列出 tdata/user_data 下的 cache 與 media_cache。請先結束 Telegram；tdata 中的帳號金鑰不會列出。",
        "只列出 tdata/user_data 下的 cache 和 media_cache。请先退出 Telegram；tdata 中的账号密钥不会列出。",
        "tdata/user_data の cache と media_cache のみ。先に Telegram を終了してください。tdata のアカウント鍵は"
        "表示されません。",
        "tdata/user_data의 cache와 media_cache만 표시합니다. 먼저 Telegram을 종료하세요. tdata의 계정 키는 "
        "표시되지 않습니다."),
    "cleanup_rebuild_chat_caches": (
        "Pictures, videos and stickers you open again are downloaded again.",
        "再次開啟的圖片、影片與貼圖會重新下載。", "再次打开的图片、视频和贴纸会重新下载。",
        "もう一度開いた画像、動画、スタンプは再ダウンロードされます。",
        "다시 여는 사진, 동영상, 스티커는 다시 다운로드됩니다."),
    "policy_filter_extensions": ("Never suggest", "不建議的副檔名", "不建议的扩展名", "候補にしない拡張子",
                                 "제안하지 않을 확장자"),
    "policy_filter_extensions_tip": (
        "File extensions separated by spaces, such as .psd .blend; folders are not affected.",
        "以空格分隔的副檔名，例如 .psd .blend；不影響資料夾。", "以空格分隔的扩展名，例如 .psd .blend；不影响文件夹。",
        "スペース区切りの拡張子（例: .psd .blend）。フォルダーには影響しません。",
        "공백으로 구분한 확장자(예: .psd .blend). 폴더에는 영향을 주지 않습니다."),
    "policy_filter_min_size": ("Smallest suggestion", "最小建議容量", "最小建议容量", "候補の最小サイズ",
                               "최소 제안 크기"),
    "policy_filter_keep_newest": ("Keep newest per rule", "每條規則保留最新", "每条规则保留最新",
                                  "ルールごとに最新を保持", "규칙별 최신 유지"),
    "policy_filter_keep_newest_tip": (
        "Leave this many of each rule's most recently changed entries out, such as the latest installer.",
        "每條規則保留這個數量的最近變更項目，例如最新的安裝檔。",
        "每条规则保留此数量的最近更改项目，例如最新的安装包。",
        "各ルールで最近変更された項目をこの数だけ除外します（最新のインストーラーなど）。",
        "각 규칙에서 최근 변경된 항목을 이 개수만큼 제외합니다(예: 최신 설치 파일)."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
