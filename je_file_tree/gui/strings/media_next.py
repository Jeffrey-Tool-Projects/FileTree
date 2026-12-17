"""Media 3.0: resolution, orientation and bit-rate flags, and the CSV export of surveyed files."""

_LABELS = {
    "media_flags": ("Notes", "標記", "标记", "特徴", "표시"),
    "media_bitrate": ("Bit rate", "位元率", "比特率", "ビットレート", "비트레이트"),
    "media_bitrate_value": ("{rate} Mbit/s", "{rate} Mbit/s", "{rate} Mbit/s", "{rate} Mbit/s", "{rate} Mbit/s"),
    "media_flag_8k": ("8K", "8K", "8K", "8K", "8K"),
    "media_flag_4k": ("4K", "4K", "4K", "4K", "4K"),
    "media_flag_portrait": ("Portrait", "直向", "纵向", "縦向き", "세로"),
    "media_flag_landscape": ("Landscape", "橫向", "横向", "横向き", "가로"),
    "media_flag_square": ("Square", "正方形", "正方形", "正方形", "정사각형"),
    "media_flag_long": ("Over an hour", "超過一小時", "超过一小时", "1 時間以上", "1시간 이상"),
    "media_flag_high_bitrate": ("High bit rate", "高位元率", "高比特率", "高ビットレート", "높은 비트레이트"),
    "media_flag_large_picture": ("Unusually large picture", "異常大的圖片", "异常大的图片", "非常に大きい画像",
                                 "매우 큰 사진"),
    "media_export": ("Export list…", "匯出清單…", "导出列表…", "一覧を書き出す…", "목록 내보내기…"),
    "media_export_tip": (
        "Every surveyed file with its state, reason, size, pixels, length, codec, bit rate and notes, as CSV",
        "以 CSV 匯出所有檢查過的檔案，含狀態、原因、大小、像素、長度、編碼、位元率與標記",
        "以 CSV 导出所有检查过的文件，含状态、原因、大小、像素、时长、编码、比特率和标记",
        "調べたすべてのファイルを状態、理由、サイズ、画素数、長さ、コーデック、ビットレート、"
        "特徴付きで CSV に書き出します",
        "검사한 모든 파일을 상태, 이유, 크기, 픽셀, 길이, 코덱, 비트레이트, 표시와 함께 CSV로 내보냅니다"),
    "media_error": ("Error as reported", "原始錯誤", "原始错误", "報告されたエラー", "보고된 오류"),
    "gallery_clear_cache": ("Clear thumbnails", "清除縮圖", "清除缩略图", "サムネイルを消去", "미리 보기 지우기"),
    "gallery_cache": ("{count} thumbnails in memory, {size} of {limit}",
                      "記憶體中 {count} 張縮圖，{size}／上限 {limit}",
                      "内存中 {count} 张缩略图，{size}／上限 {limit}",
                      "メモリ内のサムネイル {count} 件、{size}／上限 {limit}",
                      "메모리의 미리 보기 {count}개, {size} / 한도 {limit}"),
    "media_exported": ("Exported {count} files.", "已匯出 {count} 個檔案。", "已导出 {count} 个文件。",
                       "{count} 個のファイルを書き出しました。", "파일 {count}개를 내보냈습니다."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
