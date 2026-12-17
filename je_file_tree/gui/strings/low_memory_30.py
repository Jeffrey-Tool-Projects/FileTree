"""Low-memory mode."""

_LABELS = {
    "action_low_memory": ("Low-memory mode", "低記憶體模式", "低内存模式", "省メモリモード", "저메모리 모드"),
    "action_low_memory_tip": (
        "New scans read at most two folders at once and skip access times, owners and the drive table; "
        "only one duplicate, media or document search runs at a time and fewer thumbnails are kept",
        "新掃描最多同時讀取兩個資料夾，不記錄存取時間、擁有者，也不讀取磁碟機檔案表；重複檔案、媒體與文件搜尋"
        "一次只跑一項，保留的縮圖也較少",
        "新扫描最多同时读取两个文件夹，不记录访问时间、所有者，也不读取驱动器文件表；重复文件、媒体和文档搜索"
        "一次只运行一项，保留的缩略图也更少",
        "新しいスキャンは同時に 2 フォルダーまで読み、アクセス日時・所有者・ドライブのファイル表を使いません。"
        "重複・メディア・文書の検索は一度に 1 つだけ実行し、保持するサムネイルも減らします",
        "새 스캔은 한 번에 폴더를 최대 두 개까지 읽고 접근 시간, 소유자, 드라이브 파일 표를 사용하지 않습니다. "
        "중복·미디어·문서 검색은 한 번에 하나만 실행하고 보관하는 미리 보기도 줄입니다"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
