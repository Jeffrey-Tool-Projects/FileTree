"""Search expressions and reviewed batch operations."""

_LABELS = {
    "search_export_all": (
        "Export all matches (CSV)…", "匯出全部符合項目（CSV）…", "导出全部匹配项（CSV）…",
        "一致した全件を出力 (CSV)…", "일치 항목 전체 내보내기 (CSV)…"),
    "search_export_tip": (
        "Includes matches beyond the display limit. Sum counted_bytes to match the summary.",
        "包含超過顯示上限的結果。加總 counted_bytes 欄即可核對摘要容量。",
        "包含超出显示上限的结果。汇总 counted_bytes 列即可核对摘要容量。",
        "表示上限を超えた結果も含みます。counted_bytes の合計は検索結果の合計サイズです。",
        "표시 한도를 초과한 결과도 포함합니다. counted_bytes 합계로 요약 용량을 확인하세요."),
    "search_export_stopped": ("Export stopped.", "已停止匯出。", "已停止导出。", "出力を停止しました。",
                              "내보내기를 중지했습니다."),
    "batch_new_group": (
        "Create folder and move",
        "建立資料夾並移動",
        "创建文件夹并移动",
        "フォルダーを作成して移動",
        "폴더 생성 후 이동",
    ),
    "batch_export": (
        "Save results (CSV)…",
        "儲存結果 (CSV)…",
        "保存结果 (CSV)…",
        "結果を保存 (CSV)…",
        "결과 저장 (CSV)…",
    ),
    "inline_add": ("Add filter", "加入條件", "添加条件", "条件を追加", "조건 추가"),
    "inline_empty": ("Empty folders", "空資料夾", "空文件夹", "空フォルダー", "빈 폴더"),
    "inline_long": ("Long paths", "過長路徑", "过长路径", "長いパス", "긴 경로"),
    "inline_examples": (
        "size:>1GB ext:mp4,mkv modified:30d\nwidth:>=3840 duration:>60m\n"
        "duplicate:true cleanup:low cache:true\nempty:true longpath:true",
    )
    * 5,
    "inline_invalid": (
        "Invalid condition. Examples",
        "條件格式有誤，範例",
        "条件格式有误，示例",
        "条件が不正です。例",
        "잘못된 조건입니다. 예시",
    ),
    "inline_missing": (
        "Run these analyses first — {sources}",
        "請先執行分析 — {sources}",
        "请先执行分析 — {sources}",
        "先に分析してください — {sources}",
        "먼저 분석하세요 — {sources}",
    ),
    "inline_scope": (
        "Uses completed analyses only.",
        "僅比對已完成的分析結果。",
        "仅匹配已完成的分析结果。",
        "完了した分析結果のみ検索します。",
        "완료된 분석 결과만 검색합니다.",
    ),
    "inline_media": (
        "Image and video sizes",
        "圖片與影片大小",
        "图片与视频大小",
        "画像と動画のサイズ",
        "이미지 및 동영상 크기",
    ),
    "inline_cleanup": ("Smart cleanup", "智慧清理", "智能清理", "スマートクリーンアップ", "스마트 정리"),
    "inline_duplicates": ("Exact duplicates", "完全重複", "完全重复", "完全一致", "완전 중복"),
    "batch_group_none": ("No grouping", "不分類", "不分类", "分類なし", "분류 안 함"),
    "batch_group_year": (
        "Files by modified year",
        "檔案依修改年份",
        "文件按修改年份",
        "更新年別のファイル",
        "파일 수정 연도별",
    ),
    "batch_group_month": (
        "Files by modified month",
        "檔案依修改年月",
        "文件按修改年月",
        "更新年月別のファイル",
        "파일 수정 월별",
    ),
    "batch_group_extension": (
        "Files by extension",
        "檔案依副檔名",
        "文件按扩展名",
        "拡張子別のファイル",
        "파일 확장자별",
    ),
    "batch_copy": ("Copy to folder…", "複製到資料夾…", "复制到文件夹…", "フォルダーへコピー…", "폴더로 복사…"),
    "batch_copy_hint": (
        "Copy files or folders and verify them. Keep originals.",
        "複製並驗證檔案或資料夾，保留原始項目。",
        "复制并验证文件或文件夹，保留原始项目。",
        "ファイルやフォルダーをコピーして検証し、元の項目を保持します。",
        "파일이나 폴더를 복사하고 검증합니다. 원본은 유지합니다.",
    ),
    "batch_copy_apply": ("Copy and verify", "複製並驗證", "复制并验证", "コピーして検証", "복사 및 검증"),
    "batch_copy_confirm": (
        "Copy {count} items and skip {skipped}? Originals will be kept.",
        "複製 {count} 項並略過 {skipped} 項？原始項目會保留。",
        "复制 {count} 项并跳过 {skipped} 项？原始项目将保留。",
        "{count} 件をコピーして {skipped} 件をスキップしますか？元の項目は残ります。",
        "{count}개를 복사하고 {skipped}개를 건너뛸까요? 원본은 유지됩니다.",
    ),
    "namespace_reason_space": ("Insufficient free space", "可用空間不足", "可用空间不足", "空き容量不足", "공간 부족"),
    "namespace_reason_file_required": ("Files only", "僅限檔案", "仅限文件", "ファイルのみ", "파일만"),
    "batch_success": ("Completed", "已完成", "已完成", "完了", "완료"),
    "batch_pending": ("Not attempted", "未執行", "未执行", "未実行", "실행 안 함"),
    "batch_created": ("Created folder", "已建立資料夾", "已创建文件夹", "作成したフォルダー", "생성한 폴더"),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
