"""Clean-up 3.0: video editor, Telegram and Dropbox caches, and suggestion filters."""

_LABELS = {
    "cleanup_media_caches": ("DaVinci Resolve render cache", "DaVinci Resolve 算繪快取", "DaVinci Resolve 渲染缓存",
                             "DaVinci Resolve のレンダーキャッシュ", "DaVinci Resolve 렌더 캐시"),
    "cleanup_media_caches_tip": (
        "CacheClip folders of DaVinci Resolve. Close Resolve first; the original footage and projects are never "
        "listed. Adobe's Media Cache is shown under application storage instead.",
        "DaVinci Resolve 的 CacheClip 資料夾。請先關閉 Resolve；原始素材與專案不會列出。"
        "Adobe Media Cache 改列於應用程式儲存空間。",
        "DaVinci Resolve 的 CacheClip 文件夹。请先关闭 Resolve；原始素材和项目不会列出。"
        "Adobe Media Cache 改列于应用存储空间。",
        "DaVinci Resolve の CacheClip フォルダー。先に Resolve を閉じてください。"
        "元の素材とプロジェクトは表示されません。"
        "Adobe の Media Cache はアプリの保存領域に表示されます。",
        "DaVinci Resolve의 CacheClip 폴더입니다. 먼저 Resolve를 닫으세요. 원본 영상과 프로젝트는 표시되지 않습니다. "
        "Adobe Media Cache는 앱 저장 공간에 표시됩니다."),
    "cleanup_rebuild_media_caches": (
        "The editor decodes the footage again; timelines play slower until the cache is rebuilt.",
        "剪輯軟體會重新解碼素材，重建快取前時間軸播放會較慢。", "剪辑软件会重新解码素材，重建缓存前时间线播放会较慢。",
        "素材を再デコードするため、キャッシュが再作成されるまでタイムラインの再生が遅くなります。",
        "프로그램이 영상을 다시 디코딩하므로 캐시가 다시 만들어질 때까지 타임라인 재생이 느려집니다."),
    "cleanup_chat_caches": ("Telegram Desktop caches", "Telegram 桌面版快取", "Telegram 桌面版缓存",
                            "Telegram Desktop のキャッシュ", "Telegram Desktop 캐시"),
    "cleanup_chat_caches_tip": (
        "Only tdata/user_data cache and media_cache folders. Quit Telegram first; the account keys in tdata are "
        "never listed.",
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
    "cleanup_sync_caches": ("Dropbox cache", "Dropbox 快取", "Dropbox 缓存", "Dropbox のキャッシュ", "Dropbox 캐시"),
    "cleanup_sync_caches_tip": (
        "The .dropbox.cache folder in your Dropbox, which holds recently changed or deleted files for a few days. "
        "Your synced files are never listed.",
        "Dropbox 資料夾中的 .dropbox.cache，保存最近變更或刪除的檔案數天。已同步的檔案不會列出。",
        "Dropbox 文件夹中的 .dropbox.cache，保存最近更改或删除的文件数天。已同步的文件不会列出。",
        "Dropbox 内の .dropbox.cache。最近変更・削除したファイルを数日保持します。同期中のファイルは表示されません。",
        "Dropbox 안의 .dropbox.cache 폴더로 최근 변경하거나 삭제한 파일을 며칠간 보관합니다. 동기화된 파일은 "
        "표시되지 않습니다."),
    "cleanup_rebuild_sync_caches": (
        "Dropbox clears it by itself after a few days; previous versions stay available on the Dropbox website.",
        "Dropbox 會在數天後自動清除；舊版本仍可在 Dropbox 網站取得。",
        "Dropbox 会在数天后自动清除；旧版本仍可在 Dropbox 网站获取。",
        "Dropbox は数日後に自動で消去します。以前のバージョンは Dropbox のウェブサイトで取得できます。",
        "Dropbox가 며칠 뒤 자동으로 비웁니다. 이전 버전은 Dropbox 웹사이트에서 계속 받을 수 있습니다."),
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
