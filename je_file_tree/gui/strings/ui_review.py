"""Texts added by the UI and UX plan (``docs/ui-ux-plan-zh-TW.md``, items #306-#312)."""

_LABELS = {
    "answer_cancel": ("Cancel", "取消", "取消", "キャンセル", "취소"),
    "answer_delete_permanently": ("Delete permanently", "永久刪除", "永久删除", "完全に削除", "영구 삭제"),
    "answer_empty_bin": ("Empty Recycle Bin", "清空資源回收筒", "清空回收站", "ごみ箱を空にする", "휴지통 비우기"),
    "answer_compress": ("Compress", "壓縮", "压缩", "圧縮", "압축"),
    "answer_link_copies": ("Link copies", "連結副本", "链接副本", "コピーをリンク", "복사본 연결"),
    "answer_apply_names": ("Apply", "套用", "应用", "適用", "적용"),
    "answer_import_settings": ("Import", "匯入", "导入", "インポート", "가져오기"),
    "survey_failed": ("Could not read this list: {reason}", "無法讀取這份清單：{reason}", "无法读取这份列表：{reason}",
                      "この一覧を読み取れませんでした: {reason}", "이 목록을 읽을 수 없습니다: {reason}"),
    "survey_retry": ("Try again", "重試", "重试", "再試行", "다시 시도"),
    "undo_button_left": ("Undo ({count}) · {seconds} s", "復原（{count}）· {seconds} 秒",
                         "恢复（{count}）· {seconds} 秒", "元に戻す ({count}) · {seconds} 秒",
                         "실행 취소({count}) · {seconds}초"),
    "media_page_open": ("Read pictures and videos", "讀取圖片與影片", "读取图片和视频", "画像と動画を読み取る",
                        "사진과 동영상 읽기"),
    "queue_added": ("{count} added to the review queue", "已加入待審清單 {count} 項", "已添加到待审核列表 {count} 项",
                    "{count} 件を確認リストに追加しました", "검토 목록에 {count}개를 추가했습니다"),
    "nav_group_pinned": ("Pinned", "已釘選", "已置顶", "ピン留め", "고정됨"),
    "nav_group_browse": ("Browse", "瀏覽", "浏览", "閲覧", "탐색"),
    "nav_group_analyse": ("Analyse", "分析", "分析", "分析", "분석"),
    "nav_group_clean": ("Clean up", "清理", "清理", "クリーンアップ", "정리"),
    "nav_group_tools": ("Tools", "工具", "工具", "ツール", "도구"),
    "menu_edit": ("&Edit", "編輯(&E)", "编辑(&E)", "編集(&E)", "편집(&E)"),
    "menu_tools": ("&Tools", "工具(&T)", "工具(&T)", "ツール(&T)", "도구(&T)"),
    "menu_window": ("&Window", "視窗(&W)", "窗口(&W)", "ウィンドウ(&W)", "창(&W)"),
    "palette_pages": ("Go to", "前往", "转到", "移動", "이동"),
    "palette_unavailable": ("not available now", "目前無法使用", "当前不可用", "今は使えません",
                            "지금은 사용할 수 없음"),
    "nav_back_short": ("Back", "上一頁", "上一页", "戻る", "뒤로"),
    "nav_forward_short": ("Forward", "下一頁", "下一页", "進む", "앞으로"),
    "review_summary_plain": (
        "{count} entries · {logical} · disk space comes back only when you empty the Recycle Bin (up to "
        "{recoverable}). Hover for the details.",
        "{count} 個項目 · {logical} · 清空資源回收筒後才會釋放磁碟空間（最多 {recoverable}）。滑鼠移到這裡可看細節。",
        "{count} 个项目 · {logical} · 清空回收站后才会释放磁盘空间（最多 {recoverable}）。鼠标移到这里可看详情。",
        "{count} 項目 · {logical} · ディスク容量はごみ箱を空にしたときに戻ります (最大 {recoverable})。"
        "詳細はここにポインターを置いてください。",
        "{count}개 항목 · {logical} · 디스크 공간은 휴지통을 비워야 돌아옵니다(최대 {recoverable}). "
        "자세한 내용은 여기에 마우스를 올리세요.",
    ),
    "trash_keeping": ("Kept copies:", "保留的副本：", "保留的副本：", "残すコピー:", "남기는 사본:"),
    "result_not_moved_title": ("Not moved", "未移動", "未移动", "移動できませんでした", "이동되지 않음"),
    "result_skipped_title": ("Skipped", "已略過", "已跳过", "スキップしました", "건너뜀"),
    "result_changed_title": ("Changed since the scan", "掃描後已變更", "扫描后已更改", "スキャン後に変更されました",
                             "검사 후 변경됨"),
    "largest_filter_capped": ("Filter the {count} largest files by name or folder…",
                              "篩選最大的 {count} 個檔案（名稱或資料夾）…",
                              "筛选最大的 {count} 个文件（名称或文件夹）…",
                              "最大の {count} 個のファイルを名前やフォルダーで絞り込む…",
                              "가장 큰 파일 {count}개를 이름이나 폴더로 필터…"),
    "largest_none_capped": ("No match among the {count} largest files. Search the whole scan to look further.",
                            "最大的 {count} 個檔案中沒有符合的項目。可搜尋整個掃描來找更多。",
                            "最大的 {count} 个文件中没有匹配项。可搜索整个扫描来找更多。",
                            "最大の {count} 個のファイルに一致するものはありません。スキャン全体を検索してください。",
                            "가장 큰 파일 {count}개 중 일치하는 항목이 없습니다. 전체 검사를 검색해 보세요."),
    "largest_search_all": ("Search the whole scan", "搜尋整個掃描", "搜索整个扫描", "スキャン全体を検索",
                           "전체 검사 검색"),
    "problem_show_in_tree": ("Show in folder tree", "在資料夾樹中顯示", "在文件夹树中显示", "フォルダーツリーで表示",
                             "폴더 트리에서 보기"),
    "answer_compact": ("Compact disk", "壓縮虛擬磁碟", "压缩虚拟磁盘", "仮想ディスクを圧縮", "가상 디스크 압축"),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
