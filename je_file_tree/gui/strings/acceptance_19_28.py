"""Texts added while closing the stage 19–28 acceptance items (native Recycle Bin undo and others)."""

_LABELS = {
    "follow_full_read": (
        "Following changes read the whole scan again: {reason}.",
        "跟隨變更已重新讀取整個掃描：{reason}。",
        "跟随变化已重新读取整个扫描：{reason}。",
        "変更の追跡でスキャン全体を読み直しました: {reason}。",
        "변경 추적에서 스캔 전체를 다시 읽었습니다: {reason}.",
    ),
    "follow_full_overflow": (
        "too many folders changed at once to read them one by one", "一次變更的資料夾太多，無法逐一讀取",
        "一次变化的文件夹太多，无法逐个读取", "一度に変わったフォルダーが多すぎて個別に読み直せません",
        "한 번에 바뀐 폴더가 너무 많아 하나씩 읽을 수 없습니다"),
    "follow_full_notification_lost": (
        "change notifications were lost or overflowed", "變更通知遺失或溢位", "变化通知丢失或溢出",
        "変更通知が失われたかあふれました", "변경 알림이 손실되었거나 넘쳤습니다"),
    "follow_full_journal_changed": (
        "the NTFS change journal was reset or skipped records", "NTFS 變更日誌已重設或略過紀錄",
        "NTFS 更改日志已重置或跳过记录", "NTFS 変更ジャーナルがリセットされたか記録を飛ばしました",
        "NTFS 변경 저널이 초기화되었거나 기록을 건너뛰었습니다"),
    "follow_full_hard_links_changed": (
        "a hard-linked file changed names that could not all be traced", "硬連結檔案的名稱變更無法全部追蹤",
        "硬链接文件的名称变化无法全部追踪", "ハードリンクされたファイルの名前の変更をすべては追跡できませんでした",
        "하드 링크된 파일의 이름 변경을 모두 추적할 수 없었습니다"),
    "follow_full_root_changed": (
        "the scanned folder itself was renamed, moved or replaced", "掃描的資料夾本身被重新命名、移動或取代",
        "扫描的文件夹本身被重命名、移动或替换",
        "スキャンしたフォルダー自体の名前が変わったか、移動または置き換えられました",
        "스캔한 폴더 자체의 이름이 바뀌었거나 이동 또는 교체되었습니다"),
    "follow_full_backend_changed": (
        "the change feed switched to another source", "變更來源已切換", "变化来源已切换",
        "変更の取得元が切り替わりました", "변경 정보 출처가 바뀌었습니다"),
    "follow_full_scope_changed": (
        "the watched folders changed", "監看的資料夾已變更", "监视的文件夹已变化",
        "監視対象のフォルダーが変わりました", "감시하는 폴더가 바뀌었습니다"),
    "follow_full_source_operation": (
        "changes were missed while a file operation ran", "檔案操作執行期間有變更未收到",
        "文件操作运行期间有变化未收到", "ファイル操作の実行中に変更を受け取れませんでした",
        "파일 작업 중에 받지 못한 변경이 있습니다"),
    "follow_full_unknown": (
        "the change feed gave no reason", "變更來源未提供原因", "变化来源未提供原因",
        "変更の取得元は理由を示しませんでした", "변경 정보 출처가 이유를 알려 주지 않았습니다"),
    "csv_dropped": (
        "{file} was not shown: a scan or file operation started while it was read.",
        "未顯示 {file}：讀取期間已開始掃描或檔案操作。",
        "未显示 {file}：读取期间已开始扫描或文件操作。",
        "{file} は表示しませんでした: 読み込み中にスキャンまたはファイル操作が始まりました。",
        "{file}을(를) 표시하지 않았습니다: 읽는 동안 스캔이나 파일 작업이 시작되었습니다.",
    ),
    "leftover_imported": (
        "Not checked: an opened file list may come from another computer, so its folders are not compared "
        "with the programs installed here.",
        "未檢查：開啟的檔案清單可能來自另一台電腦，因此不拿它的資料夾和這台電腦安裝的程式比對。",
        "未检查：打开的文件列表可能来自另一台电脑，因此不拿它的文件夹和这台电脑安装的程序比对。",
        "確認していません: 開いたファイル一覧は別のコンピューターのものかもしれないため、"
        "そのフォルダーをこのコンピューターのプログラムと比べません。",
        "확인하지 않았습니다: 연 파일 목록은 다른 컴퓨터의 것일 수 있으므로 "
        "그 폴더를 이 컴퓨터에 설치된 프로그램과 비교하지 않습니다.",
    ),
    "undo_status_failed": ("Not restored", "未復原", "未恢复", "復元されませんでした", "복원되지 않음"),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
