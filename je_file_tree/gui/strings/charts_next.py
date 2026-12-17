"""Type ring, modification and growth heat maps, and chart exports."""

_DAYS = (("Mon", "週一", "周一", "月", "월"), ("Tue", "週二", "周二", "火", "화"), ("Wed", "週三", "周三", "水", "수"),
         ("Thu", "週四", "周四", "木", "목"), ("Fri", "週五", "周五", "金", "금"), ("Sat", "週六", "周六", "土", "토"),
         ("Sun", "週日", "周日", "日", "일"))

_LABELS = {
    **{f"chart_weekday_{day}": names for day, names in enumerate(_DAYS)},
    "chart_types_title": ("Space by file type", "各檔案類型占用", "各文件类型占用", "ファイルの種類別の容量",
                          "파일 유형별 용량"),
    "chart_type_slice": ("{name}: {size}", "{name}：{size}", "{name}：{size}", "{name}：{size}", "{name}: {size}"),
    "chart_share": ("{share} of the total", "占總量 {share}", "占总量 {share}", "全体の {share}", "전체의 {share}"),
    "chart_empty": ("No data to show", "沒有可顯示的資料", "没有可显示的数据", "表示するデータがありません",
                    "표시할 데이터가 없습니다"),
    "chart_save_png": ("Save as PNG…", "另存為 PNG…", "另存为 PNG…", "PNG で保存…", "PNG로 저장…"),
    "chart_save_svg": ("Save as SVG…", "另存為 SVG…", "另存为 SVG…", "SVG で保存…", "SVG로 저장…"),
    "chart_modified_title": ("Bytes changed per day (last 26 weeks)", "每日變更容量（近 26 週）",
                             "每日更改容量（近 26 周）", "日ごとの変更量（過去 26 週）", "일별 변경 용량(최근 26주)"),
    "chart_modified_waiting": ("The heat map is drawn when this page is open.", "開啟本頁時繪製熱度圖。",
                               "打开本页时绘制热度图。", "このページを開くとヒートマップを描きます。",
                               "이 페이지를 열면 히트맵을 그립니다."),
    "chart_modified_cell": ("{day}: {size} in {count} files", "{day}：{count} 個檔案共 {size}",
                            "{day}：{count} 个文件共 {size}", "{day}：{count} 個のファイルで {size}",
                            "{day}: 파일 {count}개, {size}"),
    "chart_modified_outside": ("Not shown: {older} older, {future} dated in the future, {unknown} without a date",
                               "未顯示：較舊 {older}、日期在未來 {future}、沒有日期 {unknown}",
                               "未显示：较旧 {older}、日期在未来 {future}、没有日期 {unknown}",
                               "表示外：古いもの {older}、未来の日付 {future}、日付なし {unknown}",
                               "표시 안 함: 오래된 항목 {older}, 미래 날짜 {future}, 날짜 없음 {unknown}"),
    "treemap_colours_size": ("By size", "依大小", "按大小", "サイズ別", "크기별"),
    "size_colour_tip": ("Darker entries are larger", "顏色越深的項目越大", "颜色越深的项目越大",
                        "色が濃いほど大きい項目です", "색이 진할수록 큰 항목입니다"),
    "size_band_below": ("Under {size}", "小於 {size}", "小于 {size}", "{size} 未満", "{size} 미만"),
    "size_band_above": ("{size} or more", "{size} 以上", "{size} 以上", "{size} 以上", "{size} 이상"),
    "chart_growth_title": ("Growth by folder", "各資料夾增長", "各文件夹增长", "フォルダー別の増加", "폴더별 증가"),
    "chart_growth_cell": ("{folder}, scan of {scan}: {change}", "{folder}，{scan} 的掃描：{change}",
                          "{folder}，{scan} 的扫描：{change}", "{folder}、{scan} のスキャン：{change}",
                          "{folder}, {scan} 스캔: {change}"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
