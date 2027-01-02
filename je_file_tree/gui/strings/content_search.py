"""Texts of the search inside files (``je_file_tree.gui.content_search``)."""

from __future__ import annotations

_LABELS: dict[str, tuple[str, str, str, str, str]] = {
    "startup_examples": (
        "Open a folder or saved scans in the window", "開啟資料夾或已儲存的掃描",
        "打开文件夹或已保存的扫描", "フォルダーや保存したスキャンを開く", "폴더 또는 저장된 스캔 열기"),
    "startup_terminal": (
        "For results in the terminal, use the CLI in the Python package.",
        "要在終端機看結果，請用 Python 套件的命令列工具。",
        "要在终端中查看结果，请使用 Python 包的命令行工具。",
        "端末で結果を見るには Python パッケージの CLI を使います。",
        "터미널에서 결과를 보려면 Python 패키지의 CLI를 사용하세요."),
    "search_startup_invalid": (
        'Use je-file-tree --open-search FOLDER --name "*.log" --contains "CACHE MISS". '
        'Use --encoding with --contains. For terminal results, run je-file-tree-cli search.',
        '範例為 je-file-tree --open-search 資料夾 --name "*.log" --contains "CACHE MISS"。'
        '指定 --encoding 時需加上 --contains。要在終端機看結果，請用 je-file-tree-cli search。',
        '示例为 je-file-tree --open-search 文件夹 --name "*.log" --contains "CACHE MISS"。'
        '指定 --encoding 时需加上 --contains。要在终端中查看结果，请用 je-file-tree-cli search。',
        '入力例は je-file-tree --open-search フォルダー --name "*.log" --contains "CACHE MISS" です。'
        '--encoding には --contains が必要です。端末で結果を見るには je-file-tree-cli search を使います。',
        '예시는 je-file-tree --open-search 폴더 --name "*.log" --contains "CACHE MISS"입니다. '
        '--encoding은 --contains와 함께 사용하세요. 터미널에서 결과를 보려면 je-file-tree-cli search를 사용하세요.'),
    "contents_prepared": (
        "The list shows files that match the filters. Press Enter in the text box to search inside them.",
        "清單列出符合篩選條件的檔案。在內容欄按 Enter，搜尋這些檔案裡的文字。",
        "列表显示符合筛选条件的文件。在内容框中按 Enter 搜索这些文件中的文字。",
        "一覧には条件に合うファイルが表示されています。内容の入力欄で Enter を押すとファイル内を検索します。",
        "목록에는 필터에 맞는 파일이 표시됩니다. 내용 입력란에서 Enter를 누르면 파일 안의 텍스트를 검색합니다."),
    "contents_line_details": (
        "Line {line} · Details", "第 {line} 行 · 詳細資訊", "第 {line} 行 · 详细信息",
        "{line} 行目の詳細", "{line}행 · 세부 정보"),
    "contents_pick_one": (
        "Select one file", "請選一份檔案", "请选择一个文件", "ファイルを 1 件選択", "파일 하나 선택"),
    "contents_line_tip": (
        "Show the first matching line number in Details. Turn on the preview there to see the text.",
        "在詳細資訊查看首筆符合的行號。要看文字，請勾選「預覽內容」。",
        "在详细信息中查看首次匹配的行号。要查看文字，请勾选“预览内容”。",
        "最初に一致した行番号を詳細に表示します。テキストを見るにはプレビューを有効にしてください。",
        "세부 정보에서 처음 일치한 행 번호를 확인합니다. 텍스트를 보려면 미리 보기를 켜세요."),
    "preview_jump": (
        "Show first match", "查看符合處", "查看匹配处", "最初の一致箇所へ", "첫 일치 보기"),
    "preview_beginning": (
        "Back to start", "回到開頭", "回到开头", "先頭に戻る", "처음으로"),
    "preview_jump_tip": (
        "Read up to 16 MiB with the search encoding and show a short excerpt around the first match.",
        "沿用搜尋時的編碼，最多讀取 16 MiB，顯示第一筆符合文字附近的短節錄。",
        "使用搜索时的编码，最多读取 16 MiB，显示首次匹配处附近的短片段。",
        "検索時の文字コードで最大 16 MiB を読み、最初に一致した箇所の前後を抜粋します。",
        "검색에 사용한 인코딩으로 최대 16 MiB를 읽고 처음 일치한 부분과 앞뒤 내용을 표시합니다."),
    "preview_beginning_tip": (
        "Return to the regular preview at the start of the file.", "回到檔案開頭的一般預覽。",
        "返回文件开头的常规预览。", "ファイルの先頭の通常のプレビューに戻ります。",
        "파일 시작 부분의 일반 미리 보기로 돌아갑니다."),
    "preview_excerpt": (
        "Excerpt around the first match", "第一筆符合處的節錄", "首次匹配处的片段",
        "最初の一致箇所の抜粋", "처음 일치한 부분의 발췌문"),
    "preview_match": (
        "Line {line} · {index}/{total}", "第 {line} 行 · {index}/{total}",
        "第 {line} 行 · {index}/{total}", "{line} 行目 · {index}/{total}", "{line}행 · {index}/{total}"),
    "contents_copy_locations": (
        "Copy paths with first matching line numbers", "複製路徑與首筆符合的行號", "复制路径和首次匹配的行号",
        "パスと最初に一致した行番号をコピー", "경로와 처음 일치한 행 번호 복사"),
    "contents_export_locations": (
        "Export all matching files with line numbers (CSV)…", "匯出全部符合檔案與行號（CSV）…",
        "导出所有匹配文件及行号（CSV）…", "一致した全ファイルと行番号を出力 (CSV)…",
        "일치한 모든 파일과 행 번호 내보내기 (CSV)…"),
    "contents_export_tip": (
        "Right-click a search result to include the first matching line number for every file.",
        "在搜尋結果上按右鍵，可一併匯出每份檔案首筆符合的行號。",
        "右键点击搜索结果，可同时导出每个文件首次匹配的行号。",
        "検索結果を右クリックすると、各ファイルで最初に一致した行番号も出力できます。",
        "검색 결과를 마우스 오른쪽 버튼으로 클릭하면 파일마다 처음 일치한 행 번호도 내보낼 수 있습니다."),
    "preview_first_line": (
        "First match at line {line}", "第一筆在第 {line} 行", "首次匹配在第 {line} 行",
        "最初の一致は {line} 行目", "첫 번째 일치 항목은 {line}행에 있습니다"),
    "preview_prev_match": (
        "Previous matching line", "上一筆搜尋結果（每行一筆）", "上一个匹配行", "前の一致行", "이전 일치 행"),
    "preview_next_match": (
        "Next matching line", "下一筆搜尋結果（每行一筆）", "下一个匹配行", "次の一致行", "다음 일치 행"),
    "preview_no_match": (
        "The search text is outside this preview or uses another encoding.",
        "預覽內找不到搜尋文字，可能位於顯示範圍外或使用其他編碼。",
        "预览中未找到搜索文本，可能超出显示范围或使用了其他编码。",
        "プレビュー内に検索文字列がありません。範囲外にあるか、文字コードが異なる可能性があります。",
        "미리 보기에 검색어가 없습니다. 표시 범위를 벗어났거나 인코딩이 다를 수 있습니다."),
    "preview_encoding": (
        "Preview text encoding", "預覽文字編碼", "预览文本编码", "プレビューの文字コード", "미리 보기 문자 인코딩"),
    "preview_encoding_tip": (
        "Read this file again using the selected encoding. The search and other files keep their settings.",
        "用所選編碼重新讀取這份檔案。搜尋和其他檔案的設定不會改變。",
        "使用所选编码重新读取此文件。搜索和其他文件的设置保持不变。",
        "選択した文字コードでこのファイルを読み直します。検索と他のファイルの設定は変わりません。",
        "선택한 인코딩으로 이 파일을 다시 읽습니다. 검색 및 다른 파일의 설정은 바뀌지 않습니다."),
    "preview_try_encoding": (
        "No readable text. For a text file, try another encoding.",
        "無法顯示文字。如果這是文字檔，請試試其他編碼。",
        "无法显示文本。如果这是文本文件，请尝试其他编码。",
        "テキストを表示できません。テキストファイルの場合は別の文字コードをお試しください。",
        "텍스트를 표시할 수 없습니다. 텍스트 파일이라면 다른 인코딩을 선택해 보세요."),
    "contents_encoding_name": (
        "File content encoding", "檔案內容編碼", "文件内容编码", "ファイルの文字コード", "파일 내용 인코딩"),
    "contents_encoding_auto": (
        "Auto encoding", "自動偵測編碼", "自动检测编码", "自動判定", "인코딩 자동 감지"),
    "contents_encoding_help": (
        "Select the encoding of files without a byte order mark. Files marked UTF-8 or UTF-16 use their own "
        "encoding. Press Enter in the text field to search again.",
        "指定沒有編碼標記的檔案要用的編碼。已有 UTF-8 或 UTF-16 標記時會依標記讀取。"
        "選好後，在文字欄按 Enter 重新搜尋。",
        "指定没有编码标记的文件所用的编码。有 UTF-8 或 UTF-16 标记时按标记读取。"
        "选择后在文本框中按 Enter 重新搜索。",
        "BOM がないファイルの文字コードを選びます。UTF-8 または UTF-16 の BOM があれば優先します。"
        "選択後、入力欄で Enter キーを押すと再検索します。",
        "바이트 순서 표시가 없는 파일의 인코딩을 선택합니다. UTF-8 또는 UTF-16 표시가 있으면 해당 인코딩을 "
        "사용합니다. 선택한 뒤 입력란에서 Enter 키를 눌러 다시 검색하세요."),
    "contents_encoding_used": (
        "Unmarked files use {encoding}.", "無編碼標記的檔案使用 {encoding}。", "无标记的文件使用 {encoding}。",
        "BOM なしのファイルは {encoding} で読み取りました。", "표시가 없는 파일에는 {encoding} 인코딩을 사용합니다."),
    "contents_encoding_error": (
        "Check the selected encoding for unreadable files.", "若有檔案無法讀取，請確認所選的編碼是否正確。",
        "如有文件无法读取，请检查所选编码。", "読み取れないファイルがある場合は文字コードを確認してください。",
        "읽지 못한 파일의 인코딩이 올바른지 확인하세요."),
    "contents_encoding_utf_8": ("UTF-8",) * 5,
    "contents_encoding_utf_16le": ("UTF-16 LE",) * 5,
    "contents_encoding_utf_16be": ("UTF-16 BE",) * 5,
    "contents_encoding_big5": ("Big5",) * 5,
    "contents_encoding_cp950": ("CP950",) * 5,
    "contents_encoding_gb18030": ("GB18030",) * 5,
    "contents_encoding_shift_jis": ("Shift_JIS",) * 5,
    "contents_encoding_cp932": ("CP932",) * 5,
    "contents_encoding_cp949": ("CP949",) * 5,
    "contents_encoding_cp1252": ("Windows-1252",) * 5,
    "contents_text": (
        "Text inside the files found", "找到的檔案中包含的文字", "找到的文件中包含的文字",
        "見つかったファイルに含まれる文字列", "찾은 파일에 들어 있는 텍스트"),
    "contents_find": (
        "Search inside files", "搜尋檔案內容", "搜索文件内容", "ファイルの中を検索", "파일 내용 검색"),
    "contents_all": (
        "Show all matches", "顯示所有符合項目", "显示所有匹配项目", "すべての検索結果を表示", "모든 검색 결과 표시"),
    "contents_tip": (
        "Read the files found, up to {size} of each, and keep those that contain the text. Files kept only "
        "online are not downloaded.",
        "讀取找到的檔案（每個最多 {size}），只留下包含這段文字的檔案。不會下載僅限線上的檔案。",
        "读取找到的文件（每个最多 {size}），只留下包含这段文字的文件。不会下载仅联机的文件。",
        "見つかったファイルを読み取り (各 {size} まで)、この文字列を含むものだけを残します。"
        "オンラインのみのファイルはダウンロードしません。",
        "찾은 파일을 읽어(파일마다 최대 {size}) 이 텍스트가 들어 있는 것만 남깁니다. 온라인 전용 파일은 내려받지 "
        "않습니다."),
    "contents_running": (
        "Read {done} of {total} files…", "已讀取 {done}／{total} 個檔案…", "已读取 {done}／{total} 个文件…",
        "{total} 個中 {done} 個のファイルを読み取りました…", "파일 {total}개 중 {done}개 읽음…"),
    "contents_stopped": (
        "Stopped before every file was read. The list shows all matches.",
        "已在讀完所有檔案前停止，清單顯示所有符合項目。", "已在读完所有文件前停止，列表显示所有匹配项目。",
        "すべてのファイルを読み取る前に停止しました。一覧にはすべての検索結果が表示されています。",
        "모든 파일을 읽기 전에 중지했습니다. 목록에는 모든 검색 결과가 표시됩니다."),
    "contents_found": (
        "{found} of {total} files contain “{text}”.", "{total} 個檔案中有 {found} 個包含「{text}」。",
        "{total} 个文件中有 {found} 个包含“{text}”。",
        "{total} 個のファイルのうち {found} 個に「{text}」が含まれています。",
        "파일 {total}개 중 {found}개에 “{text}”이(가) 들어 있습니다."),
    "contents_left_out": (
        "Not searched: {reasons}.", "未搜尋：{reasons}。", "未搜索：{reasons}。", "検索していないもの: {reasons}。",
        "검색하지 않음: {reasons}."),
    "contents_separator": (
        ", ", "、", "、", "、", ", "),
    "contents_online": (
        "{count} kept only online", "{count} 個僅限線上", "{count} 个仅联机", "オンラインのみ {count} 個",
        "온라인 전용 {count}개"),
    "contents_binary": (
        "{count} that are not text", "{count} 個不是文字檔", "{count} 个不是文本文件",
        "テキストではないもの {count} 個", "텍스트가 아닌 파일 {count}개"),
    "contents_unreadable": (
        "{count} that could not be read or changed since the scan", "{count} 個無法讀取或在掃描後變更過",
        "{count} 个无法读取或在扫描后更改过", "読み取れないかスキャン後に変更されたもの {count} 個",
        "읽을 수 없거나 스캔 후 바뀐 파일 {count}개"),
    "contents_shortened": (
        "Only the first {size} of {count} larger files was searched, without a match.",
        "有 {count} 個較大的檔案只搜尋了前 {size}，其中沒有找到。",
        "有 {count} 个较大的文件只搜索了前 {size}，其中没有找到。",
        "大きいファイル {count} 個は先頭の {size} だけを検索し、見つかりませんでした。",
        "큰 파일 {count}개는 처음 {size}만 검색했으며 찾지 못했습니다."),
    "contents_folders": (
        "Folders among the matches were not opened.", "符合項目中的資料夾沒有打開搜尋。",
        "匹配项目中的文件夹没有打开搜索。", "検索結果に含まれるフォルダーの中は検索していません。",
        "검색 결과에 있는 폴더 안은 검색하지 않았습니다."),
    "contents_later": (
        "The scan has changed since: search again to include new and changed files.",
        "之後掃描結果有變動：要包含新增和變更的檔案，請再搜尋一次。",
        "之后扫描结果有变动：要包含新增和更改的文件，请再搜索一次。",
        "その後スキャン結果が変わりました。新しいファイルや変更されたファイルも含めるには、もう一度検索してください。",
        "그 뒤로 스캔 결과가 바뀌었습니다. 새 파일과 바뀐 파일을 포함하려면 다시 검색하세요."),
}
STRINGS: dict[str, dict[str, str]] = {
    language: {key: texts[index] for key, texts in _LABELS.items()}
    for index, language in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
