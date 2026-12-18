"""Features found missing in a comparison with WizTree: tree expansion, decimal units, CSV import."""

_LABELS = {
    "action_rescan_selected": ("Rescan selected folder", "重新掃描選取的資料夾", "重新扫描选中的文件夹",
                               "選択したフォルダーを再スキャン", "선택한 폴더 다시 검사"),
    "action_rescan_selected_tip": (
        "Read the selected folder (or the selected file's folder) again and update the totals",
        "重新讀取選取的資料夾（或選取檔案所在的資料夾）並更新總量",
        "重新读取选中的文件夹（或选中文件所在的文件夹）并更新总量",
        "選択したフォルダー (または選択したファイルのフォルダー) を読み直して合計を更新します",
        "선택한 폴더(또는 선택한 파일의 폴더)를 다시 읽고 합계를 갱신합니다",
    ),
    "action_rename": ("Rename…", "重新命名…", "重命名…", "名前の変更…", "이름 바꾸기…"),
    "action_rename_tip": (
        "Rename the selected entries after previewing every new name",
        "預覽所有新名稱後，重新命名選取的項目",
        "预览所有新名称后，重命名选中的项目",
        "新しい名前をすべて確認してから、選択した項目の名前を変更します",
        "새 이름을 모두 미리 본 뒤 선택한 항목의 이름을 바꿉니다",
    ),
    "action_open_csv": ("Open CSV file list…", "開啟 CSV 檔案清單…", "打开 CSV 文件列表…", "CSV ファイル一覧を開く…",
                        "CSV 파일 목록 열기…"),
    "action_open_csv_tip": (
        "Show a file list exported by WizTree or FileTree as read-only results, without scanning",
        "不掃描，直接以唯讀結果顯示 WizTree 或 FileTree 匯出的檔案清單",
        "不扫描，直接以只读结果显示 WizTree 或 FileTree 导出的文件列表",
        "スキャンせずに、WizTree または FileTree が書き出したファイル一覧を読み取り専用の結果として表示します",
        "검사하지 않고 WizTree 또는 FileTree가 내보낸 파일 목록을 읽기 전용 결과로 표시합니다",
    ),
    "csv_list_filter": ("File lists (*.csv *.tsv *.txt)", "檔案清單 (*.csv *.tsv *.txt)",
                        "文件列表 (*.csv *.tsv *.txt)", "ファイル一覧 (*.csv *.tsv *.txt)",
                        "파일 목록 (*.csv *.tsv *.txt)"),
    "csv_reading": ("Reading {file}…", "正在讀取 {file}…", "正在读取 {file}…", "{file} を読み込み中…",
                    "{file} 읽는 중…"),
    "csv_opened": (
        "Opened {file}: {count} files. A file list is read-only: nothing in it can be moved or deleted here.",
        "已開啟 {file}：{count} 個檔案。檔案清單為唯讀，無法在此移動或刪除其中的項目。",
        "已打开 {file}：{count} 个文件。文件列表为只读，无法在此移动或删除其中的项目。",
        "{file} を開きました（{count} ファイル）。ファイル一覧は読み取り専用で、ここから移動や削除はできません。",
        "{file}을(를) 열었습니다(파일 {count}개). 파일 목록은 읽기 전용이므로 여기서 이동하거나 삭제할 수 없습니다.",
    ),
    "csv_failed": ("{file} could not be opened: {reason}", "無法開啟 {file}：{reason}", "无法打开 {file}：{reason}",
                   "{file} を開けませんでした: {reason}", "{file}을(를) 열 수 없습니다: {reason}"),
    "column_newest": ("Newest change inside", "內容最後變更", "内容最后更改", "中身の最終変更", "내부 최근 변경"),
    "action_decimal_units": ("1 KB = 1,000 bytes (decimal, as macOS)", "1 KB = 1,000 位元組（十進位，同 macOS）",
                             "1 KB = 1,000 字节（十进制，同 macOS）", "1 KB = 1,000 バイト (10 進、macOS と同じ)",
                             "1 KB = 1,000바이트(10진수, macOS와 같음)"),
    "action_decimal_units_tip": (
        "Show sizes counting 1,000 bytes per KB, as macOS and drive makers do; off counts 1,024, as Windows does",
        "以每 KB 1,000 位元組顯示大小，與 macOS 及硬碟廠商相同；關閉時以 1,024 計算，與 Windows 相同",
        "以每 KB 1,000 字节显示大小，与 macOS 及硬盘厂商相同；关闭时按 1,024 计算，与 Windows 相同",
        "macOS やドライブ メーカーと同じく 1 KB を 1,000 バイトとしてサイズを表示します。"
        "オフでは Windows と同じく 1,024 です",
        "macOS 및 드라이브 제조사처럼 1KB를 1,000바이트로 계산해 크기를 표시합니다. "
        "끄면 Windows처럼 1,024로 계산합니다",
    ),
    "action_expand_all": ("Expand all folders", "展開所有資料夾", "展开所有文件夹", "すべてのフォルダーを展開",
                          "모든 폴더 펼치기"),
    "action_expand_all_tip": (
        "Open every folder below the selected folder, or the whole tree, up to 2,000 folders",
        "展開選取資料夾（或整個樹狀清單）底下的所有資料夾，最多 2,000 個",
        "展开选中文件夹（或整个树状列表）下的所有文件夹，最多 2,000 个",
        "選択したフォルダー (またはツリー全体) の下のフォルダーをすべて展開します (最大 2,000 個)",
        "선택한 폴더(또는 트리 전체) 아래의 모든 폴더를 펼칩니다(최대 2,000개)",
    ),
    "action_collapse_all": ("Collapse all folders", "收合所有資料夾", "折叠所有文件夹",
                            "すべてのフォルダーを折りたたむ", "모든 폴더 접기"),
    "action_collapse_all_tip": ("Close every folder of the folder tree", "收合資料夾樹中的所有資料夾",
                                "折叠文件夹树中的所有文件夹", "フォルダー ツリーのフォルダーをすべて折りたたみます",
                                "폴더 트리의 모든 폴더를 접습니다"),
    "menu_expand_below": ("Expand all below", "展開底下所有資料夾", "展开下面所有文件夹", "下をすべて展開",
                          "아래 모두 펼치기"),
    "tree_expand_limited": (
        "Expanded the first {count} folders, the largest first; expand a folder below to see more.",
        "已依大小優先展開前 {count} 個資料夾；可再從底下的資料夾展開更多。",
        "已按大小优先展开前 {count} 个文件夹；可再从下面的文件夹展开更多。",
        "大きい順に最初の {count} 個のフォルダーを展開しました。さらに見るには下のフォルダーから展開してください。",
        "큰 순서로 처음 {count}개 폴더를 펼쳤습니다. 더 보려면 아래 폴더에서 펼치세요.",
    ),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
