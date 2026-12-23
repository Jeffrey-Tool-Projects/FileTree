"""Texts of the HTML page whose folders open with a click (``je_file_tree.core.report_page``)."""

from __future__ import annotations

_LABELS: dict[str, tuple[str, str, str, str, str]] = {
    "action_export_report_page": (
        "Folder page to click through (HTML)…", "可點選瀏覽的資料夾頁面（HTML）…", "可点击浏览的文件夹页面（HTML）…",
        "クリックで開けるフォルダーのページ(HTML)…", "눌러서 살펴보는 폴더 페이지(HTML)…"),
    "action_export_report_page_tip": (
        "Save one offline page whose folders open with a click, for any web browser",
        "儲存成單一離線網頁，用任何瀏覽器都能逐層點開資料夾", "保存为单个离线网页，用任何浏览器都能逐层点开文件夹",
        "フォルダーをクリックで開ける 1 つのオフラインページを保存。どのブラウザーでも使えます",
        "어느 브라우저에서나 폴더를 눌러 열 수 있는 오프라인 페이지 하나로 저장"),
    "page_trail": ("Open folder", "目前資料夾", "当前文件夹", "開いているフォルダー", "열려 있는 폴더"),
    "page_whole": ("Whole scan", "整次掃描", "整次扫描", "スキャン全体", "전체 스캔"),
    "page_rest": ("{count} smaller entries, not listed", "另有 {count} 個較小的項目未列出",
                  "另有 {count} 个较小的项目未列出",
                  "ほかに小さい項目が {count} 個 (一覧にはありません)", "더 작은 항목 {count}개는 목록에 없음"),
    "page_left_out": ("contents not in this page", "內容未收錄於本頁", "内容未收录于本页",
                      "中身はこのページにありません", "내용은 이 페이지에 없음"),
    "page_link": ("link", "連結", "链接", "リンク", "링크"),
    "page_unreadable": ("could not be read", "無法讀取", "无法读取", "読み取れません", "읽을 수 없음"),
    "page_empty": ("This folder is empty.", "這個資料夾是空的。", "这个文件夹是空的。",
                   "このフォルダーは空です。", "이 폴더는 비어 있습니다."),
    "page_shown": (
        "This page holds the largest {shown} of the scan's {total} entries.",
        "本頁收錄整次掃描 {total} 個項目中最大的 {shown} 個。", "本页收录整次扫描 {total} 个项目中最大的 {shown} 个。",
        "スキャンした {total} 項目のうち、大きいほうから {shown} 項目を収録しています。",
        "스캔한 항목 {total}개 가운데 큰 순서로 {shown}개가 들어 있습니다."),
    "page_no_script": (
        "This browser does not run the page's script, so folders cannot be opened here. The tables below still work.",
        "這個瀏覽器沒有執行本頁的指令碼，所以無法在這裡點開資料夾。下方的表格仍可使用。",
        "这个浏览器没有运行本页的脚本，所以无法在这里点开文件夹。下方的表格仍可使用。",
        "このブラウザーではページのスクリプトが動かないため、フォルダーを開けません。下の表は使えます。",
        "이 브라우저에서 페이지의 스크립트가 실행되지 않아 폴더를 열 수 없습니다. 아래 표는 볼 수 있습니다."),
}
STRINGS: dict[str, dict[str, str]] = {
    language: {key: texts[index] for key, texts in _LABELS.items()}
    for index, language in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
