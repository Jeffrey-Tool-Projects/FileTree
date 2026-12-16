"""Similar documents, chained keep rules and the picture overlay."""

_LABELS = {
    "dupe_documents": ("Similar text documents", "文字相似的文件", "文字相似的文档", "本文が似た文書",
                       "텍스트가 비슷한 문서"),
    "dupe_structure": ("Similar document structure", "結構相似的文件", "结构相似的文档", "構造が似た文書",
                       "구조가 비슷한 문서"),
    "dupe_documents_hint": (
        "Compares words in text, Markdown, CSV, JSON, code, DOCX and ODT files (first 2 MiB). Edited copies "
        "and versions group together; open them side by side before deciding.",
        "比對文字、Markdown、CSV、JSON、程式碼、DOCX 與 ODT 檔案的字詞（前 2 MiB）。修改過的副本與版本會歸為一組，"
        "決定前請並排檢視。",
        "比较文本、Markdown、CSV、JSON、代码、DOCX 和 ODT 文件的字词（前 2 MiB）。修改过的副本和版本会归为一组，"
        "决定前请并排查看。",
        "テキスト、Markdown、CSV、JSON、コード、DOCX、ODT の単語を比較します（先頭 2 MiB）。編集したコピーや"
        "版がまとまります。決める前に並べて確認してください。",
        "텍스트, Markdown, CSV, JSON, 코드, DOCX, ODT 파일의 단어를 비교합니다(처음 2MiB). 수정한 사본과 "
        "버전이 묶입니다. 결정하기 전에 나란히 확인하세요."),
    "dupe_structure_hint": (
        "Compares JSON keys, XML and HTML tags, YAML keys and CSV columns in order, so files made from one "
        "template group together even when their values differ.",
        "依序比對 JSON 鍵、XML 與 HTML 標籤、YAML 鍵和 CSV 欄位，同一範本產生的檔案即使內容不同也會歸為一組。",
        "依次比较 JSON 键、XML 和 HTML 标签、YAML 键和 CSV 列，同一模板生成的文件即使内容不同也会归为一组。",
        "JSON のキー、XML と HTML のタグ、YAML のキー、CSV の列を順に比較し、同じテンプレートから作った"
        "ファイルは値が違ってもまとまります。",
        "JSON 키, XML·HTML 태그, YAML 키, CSV 열을 순서대로 비교하므로 같은 템플릿으로 만든 파일은 값이 "
        "달라도 묶입니다."),
    "dupe_documents_distance": ("Allowed difference (%):", "容許差異（%）：", "允许差异（%）：", "許容する違い（%）：",
                                "허용 차이(%):"),
    "dupe_then": ("Then by", "其次依", "其次按", "次に", "다음 기준"),
    "dupe_then_none": ("No further rule", "不再比較", "不再比较", "これ以上比べない", "추가 기준 없음"),
    "dupe_then_rule": ("then {rule}", "其次：{rule}", "其次：{rule}", "次に：{rule}", "다음: {rule}"),
    "compare_previous_group": ("Previous group", "上一組", "上一组", "前のグループ", "이전 그룹"),
    "compare_next_group": ("Next group", "下一組", "下一组", "次のグループ", "다음 그룹"),
    "compare_queue_right": ("Add right copy to review queue", "右側副本加入待審", "右侧副本加入待审",
                            "右のコピーを確認待ちに追加", "오른쪽 사본을 검토 대기에 추가"),
    "compare_queued": ("Added {name} ({count} in this comparison)", "已加入 {name}（本次比較共 {count} 個）",
                       "已加入 {name}（本次比较共 {count} 个）", "{name} を追加しました（この比較で {count} 件）",
                       "{name} 추가됨(이번 비교에서 {count}개)"),
    "overlay_title": ("Overlay", "疊圖比較", "叠图比较", "重ねて比較", "겹쳐 비교"),
    "overlay_mode": ("Overlay mode", "疊圖方式", "叠图方式", "重ね方", "겹치기 방식"),
    "overlay_difference": ("Difference", "差異", "差异", "差分", "차이"),
    "overlay_blend": ("Slide between", "滑動對照", "滑动对照", "スライドで比較", "슬라이드 비교"),
    "overlay_amount": ("Right picture share", "右側圖片比例", "右侧图片比例", "右の画像の割合", "오른쪽 사진 비율"),
    "overlay_waiting": ("Show both previews to compare them.", "兩側都顯示預覽後即可比較。",
                        "两侧都显示预览后即可比较。",
                        "両方のプレビューを表示すると比較できます。", "양쪽 미리 보기를 표시하면 비교할 수 있습니다."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
