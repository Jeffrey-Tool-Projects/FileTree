"""The organize rule editor and its saved templates."""

_LABELS = {
    "menu_organize": ("Organize with rules…", "依規則整理…", "按规则整理…", "ルールで整理…", "규칙으로 정리…"),
    "organize_hint": (
        "Each file goes to the first rule it matches; files no rule matches stay where they are. Preview, then "
        "confirm. Nothing moves before you confirm.",
        "每個檔案套用第一條符合的規則，沒有符合的檔案留在原處。先預覽再確認，確認前不會移動任何檔案。",
        "每个文件套用第一条符合的规则，没有符合的文件留在原处。先预览再确认，确认前不会移动任何文件。",
        "各ファイルは最初に一致したルールで移動し、一致しないファイルはそのままです。プレビューしてから確定します。"
        "確定するまで何も移動しません。",
        "각 파일은 처음 일치한 규칙을 따르고, 일치하지 않는 파일은 그대로 둡니다. 미리 본 뒤 확인하며, 확인하기 "
        "전에는 아무것도 이동하지 않습니다."),
    "organize_template": ("Template", "範本", "模板", "テンプレート", "템플릿"),
    "organize_rules": ("Rules", "規則", "规则", "ルール", "규칙"),
    "organize_default": ("Pictures, videos and other files", "圖片、影片與其他檔案", "图片、视频和其他文件",
                         "画像・動画・その他のファイル", "사진, 동영상 및 기타 파일"),
    "organize_rule_media": ("Pictures and videos by year", "圖片影片依年份", "图片视频按年份", "画像と動画を年別に",
                            "사진과 동영상 연도별"),
    "organize_rule_other": ("Other files by type", "其他檔案依類型", "其他文件按类型", "その他を種類別に",
                            "기타 파일 유형별"),
    "organize_new_rule": ("New rule", "新規則", "新规则", "新しいルール", "새 규칙"),
    "organize_rule": ("Rule", "規則", "规则", "ルール", "규칙"),
    "organize_folder": ("Destination folder", "目的資料夾", "目标文件夹", "移動先フォルダー", "대상 폴더"),
    "organize_group": ("Group by", "分組", "分组", "分け方", "분류"),
    "organize_types": ("Types", "類型", "类型", "種類", "유형"),
    "organize_types_tip": ("Types (separated by spaces): {types}", "類型（以空格分隔）：{types}",
                           "类型（以空格分隔）：{types}", "種類（スペース区切り）：{types}",
                           "유형(공백으로 구분): {types}"),
    "organize_extensions": ("Extensions", "副檔名", "扩展名", "拡張子", "확장자"),
    "organize_min_mib": ("At least MiB", "至少 MiB", "至少 MiB", "最小 MiB", "최소 MiB"),
    "organize_older_days": ("Older than days", "超過天數", "超过天数", "経過日数", "경과 일수"),
    "organize_add": ("Add rule", "新增規則", "添加规则", "ルールを追加", "규칙 추가"),
    "organize_remove": ("Remove rule", "移除規則", "移除规则", "ルールを削除", "규칙 제거"),
    "organize_save": ("Save template…", "儲存範本…", "保存模板…", "テンプレートを保存…", "템플릿 저장…"),
    "organize_delete": ("Forget template", "刪除範本", "删除模板", "テンプレートを消去", "템플릿 삭제"),
    "organize_import": ("Import template…", "匯入範本…", "导入模板…", "テンプレートを読み込む…", "템플릿 가져오기…"),
    "organize_export": ("Export template…", "匯出範本…", "导出模板…", "テンプレートを書き出す…", "템플릿 내보내기…"),
    "organize_invalid": ("Rule {row} is incomplete or invalid.", "第 {row} 條規則不完整或無效。",
                         "第 {row} 条规则不完整或无效。", "{row} 番目のルールが不完全または無効です。",
                         "{row}번째 규칙이 불완전하거나 잘못되었습니다."),
    "organize_too_large": ("The template file is too large.", "範本檔案過大。", "模板文件过大。",
                           "テンプレートファイルが大きすぎます。", "템플릿 파일이 너무 큽니다."),
    "organize_no_files": ("The selection holds no files to organize.", "所選範圍沒有可整理的檔案。",
                          "所选范围没有可整理的文件。", "選択範囲に整理するファイルがありません。",
                          "선택한 범위에 정리할 파일이 없습니다."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
