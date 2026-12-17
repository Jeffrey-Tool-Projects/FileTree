"""Localized controls and feedback."""

_LABELS = {
    "action_local_index": (
        "Local scan index…",
        "本機掃描索引…",
        "本地扫描索引…",
        "ローカルスキャン索引…",
        "로컬 검사 색인…",
    ),
    "action_local_index_tip": (
        "Manage saved scan and media data",
        "管理掃描與媒體快取",
        "管理扫描与媒体缓存",
        "スキャンとメディアのキャッシュを管理",
        "검사 및 미디어 캐시 관리",
    ),
    "index_store": (
        "Keep scan data, hashes and media headers",
        "保留掃描索引、雜湊與媒體檔頭",
        "保留扫描索引、哈希与媒体文件头",
        "スキャン索引、ハッシュとメディア情報を保存",
        "검사 색인, 해시 및 미디어 헤더 보관",
    ),
    "index_resume": (
        "Rescan the last indexed folder on startup",
        "啟動時重新掃描上次建立索引的資料夾",
        "启动时重新扫描上次建立索引的文件夹",
        "起動時に前回のフォルダーを再スキャン",
        "시작할 때 마지막 색인 폴더 다시 검사",
    ),
    "index_limit": (
        "Storage limit",
        "容量上限",
        "容量上限",
        "容量上限",
        "저장 한도",
    ),
    "index_clear": (
        "Clear index and rebuild on next scan",
        "清除索引，下次掃描時重建",
        "清除索引，下次扫描时重建",
        "索引を消去し次回再構築",
        "색인 지우고 다음 검사 시 다시 만들기",
    ),
    "index_explain": (
        "Stored locally. Clear the index to reclaim space after reducing the limit. Disabling stops new "
        "scans from saving data.",
        "資料只存於本機。調低上限後可清除索引以釋放空間。停用後新掃描不再寫入。",
        "数据仅保存在本地。调低上限后可清除索引以释放空间。停用后新扫描不再写入。",
        "ローカルに保存します。上限を下げた後は消去して空き容量を確保できます。無効にすると新しいスキャンは保存されません。",
        "로컬에 저장합니다. 한도를 줄인 후 색인을 지우면 공간이 확보됩니다. 끄면 새 검사 결과를 저장하지 않습니다.",
    ),
    "index_preview": (
        "Last scan, unverified · {files} files · {size}",
        "上次掃描，尚未驗證 · {files} 個檔案 · {size}",
        "上次扫描，尚未验证 · {files} 个文件 · {size}",
        "前回のスキャン（未確認）· {files} ファイル · {size}",
        "이전 검사(미확인) · 파일 {files}개 · {size}",
    ),
    "index_changes": (
        "Files added {added} · changed {modified} · removed {removed}",
        "檔案新增 {added} · 修改 {modified} · 移除 {removed}",
        "文件新增 {added} · 修改 {modified} · 移除 {removed}",
        "ファイル追加 {added} · 変更 {modified} · 削除 {removed}",
        "파일 추가 {added} · 변경 {modified} · 삭제 {removed}",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
