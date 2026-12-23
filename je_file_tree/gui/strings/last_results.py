"""Localized texts of opening the last result of a folder."""

_LABELS = {
    "reopen_store": (
        "Keep the last result of a folder and open it at once",
        "保留資料夾上次的結果，下次直接開啟",
        "保留文件夹上次的结果，下次直接打开",
        "フォルダーの前回の結果を保存し、次回すぐに開く",
        "폴더의 마지막 결과를 보관하고 다음에 바로 열기",
    ),
    "reopen_explain": (
        "Only what changed since is read again. On other than "
        "local NTFS drives, or when Windows no longer knows "
        "what changed, the earlier result is shown while the "
        "folder is scanned. The names of all files are stored "
        "on this computer, for the last {keep} folders. Rescan always reads everything.",
        "只重新讀取之後變動的部分。如果不是本機 NTFS 磁碟，或 Windows 已沒有變動紀錄，會先顯示先前的結果，"
        "同時重新掃描。"
        "所有檔案名稱會存在這台電腦，最多保留最近 {keep} 個資料夾。「重新掃描」一律讀取全部內容。",
        "只重新读取之后变动的部分。如果不是本地 NTFS 磁盘，或 Windows 已没有变动记录，会先显示之前的结果，"
        "同时重新扫描。"
        "所有文件名会保存在这台电脑，最多保留最近 {keep} 个文件夹。“重新扫描”始终读取全部内容。",
        "その後に変わった部分だけを読み直します。ローカルの NTFS ドライブ以外の場合や、Windows "
        "に変更の記録が残っていない場合は、"
        "前回の結果を表示しながらスキャンします。すべてのファイル名がこのコンピューターに保存されます（最近の "
        "{keep} フォルダー分）。"
        "「再スキャン」は常にすべてを読み取ります。",
        "이후 바뀐 부분만 다시 읽습니다. 로컬 NTFS 드라이브가 아니거나 Windows에 변경 기록이 남아 있지 않으면 "
        "이전 결과를 표시하면서 "
        "폴더를 스캔합니다. 모든 파일 이름이 이 컴퓨터에 저장되며 최근 폴더 {keep}개까지 보관합니다. ‘다시 "
        "스캔’은 항상 전체를 읽습니다.",
    ),
    "reopen_clear": (
        "Remove kept results ({count} · {size})",
        "移除保留的結果（{count} 個 · {size}）",
        "移除保留的结果（{count} 个 · {size}）",
        "保存した結果を削除（{count} 件 · {size}）",
        "보관된 결과 제거({count}개 · {size})",
    ),
    "reopened_current": (
        "Opened from the scan of {time}. Folders read again because they changed: {count}.",
        "開啟自 {time} 的掃描結果，已重新讀取有變動的資料夾：{count} 個。",
        "打开自 {time} 的扫描结果，已重新读取有变动的文件夹：{count} 个。",
        "{time} のスキャン結果を開きました。変更があったため読み直したフォルダー: {count}。",
        "{time}의 스캔 결과를 열었습니다. 변경되어 다시 읽은 폴더: {count}개.",
    ),
    "reopened_older": (
        "This is the earlier result of {time}. Changes since "
        "then appear once the folder has been scanned again.",
        "這是 {time} 的結果。之後的變動要等資料夾重新掃描完成才會顯示。",
        "这是 {time} 的结果。之后的变动要等文件夹重新扫描完成才会显示。",
        "{time} の結果を表示しています。その後の変更は、フォルダーの再スキャンが終わると表示されます。",
        "{time}의 결과입니다. 이후 변경 사항은 폴더를 다시 스캔한 뒤 표시됩니다.",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
