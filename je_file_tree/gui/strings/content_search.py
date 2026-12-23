"""Texts of the search inside files (``je_file_tree.gui.content_search``)."""

from __future__ import annotations

_LABELS: dict[str, tuple[str, str, str, str, str]] = {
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
