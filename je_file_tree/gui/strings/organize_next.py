"""Rename tokens, find and replace, and grouping by file type."""

_LABELS = {
    "namespace_tokens": (
        "Tokens: {name} {stem} {ext} {n} {n:3} {date} {time} {year} {month} {day} {parent} {width} {height} "
        "{camera} {taken} {artist} {title}. An entry whose value is unknown is listed as an error.",
        "可用代換：{name} {stem} {ext} {n} {n:3} {date} {time} {year} {month} {day} {parent} {width} {height} "
        "{camera} {taken} {artist} {title}。無法取得數值的項目會列為錯誤。",
        "可用替换：{name} {stem} {ext} {n} {n:3} {date} {time} {year} {month} {day} {parent} {width} {height} "
        "{camera} {taken} {artist} {title}。无法获取数值的项目会列为错误。",
        "使える置換：{name} {stem} {ext} {n} {n:3} {date} {time} {year} {month} {day} {parent} {width} {height} "
        "{camera} {taken} {artist} {title}。値が不明な項目はエラーとして表示されます。",
        "사용 가능한 토큰: {name} {stem} {ext} {n} {n:3} {date} {time} {year} {month} {day} {parent} {width} "
        "{height} {camera} {taken} {artist} {title}. 값을 알 수 없는 항목은 오류로 표시됩니다."),
    "namespace_find": ("Find (regex)", "尋找（正規表示式）", "查找（正则表达式）", "検索（正規表現）", "찾기(정규식)"),
    "namespace_find_tip": ("Applied to the name before the extension; leave empty to keep it.",
                           "套用到副檔名之前的名稱；留空則不變更。", "应用到扩展名之前的名称；留空则不更改。",
                           "拡張子より前の名前に適用します。空欄なら変更しません。",
                           "확장자 앞 이름에 적용합니다. 비워 두면 바꾸지 않습니다."),
    "namespace_replace": ("Replace with", "取代為", "替换为", "置換後", "바꿀 내용"),
    "namespace_replace_tip": ("Plain text; separators and reserved characters are not allowed.",
                              "純文字，不可包含路徑分隔字元與保留字元。", "纯文本，不能包含路径分隔符和保留字符。",
                              "プレーンテキスト。区切り文字や予約文字は使えません。",
                              "일반 텍스트이며 구분자와 예약 문자는 사용할 수 없습니다."),
    "batch_group_type": ("By file type", "依檔案類型", "按文件类型", "ファイルの種類別", "파일 유형별"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
