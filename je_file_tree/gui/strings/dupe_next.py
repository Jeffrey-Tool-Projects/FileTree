"""Additional duplicate comparison modes and recommendation evidence."""

_LABELS = {
    "bursts": ("Possible photo bursts", "疑似連拍照片", "疑似连拍照片", "連写の候補", "연속 촬영 후보"),
    "bursts_hint": (
        "Similar shots up to 2 s apart with matching EXIF camera model and offset. Review manually.",
        "相機型號、時區偏移相符，拍攝間隔不超過 2 秒且畫面相似。缺少型號或原始拍攝時間會略過，請人工確認。",
        "相机型号、时区偏移相符，拍摄间隔不超过 2 秒且画面相似。缺少型号或原始拍摄时间会跳过，请人工确认。",
        "EXIF の機種と時差が一致し、撮影間隔が 2 秒以内の類似写真です。目視で確認してください。",
        "EXIF 기종과 시차가 같고 촬영 간격이 2초 이내인 유사 사진입니다. 직접 확인하세요."),
    "capture": ("{camera} · {taken}",) * 5,
    "variant_dist": ("Hash distance (0–6)", "雜湊距離（0–6）", "哈希距离（0–6）", "ハッシュ距離 (0～6)",
                     "해시 거리(0~6)"),
    "variants": ("Cropped or rotated photos", "裁切或旋轉的圖片", "裁剪或旋转的图片",
                 "切り抜き・回転画像", "잘리거나 회전된 사진"),
    "variants_hint": (
        "Compare quarter turns and centre crops of up to 5,000 images. Review matches visually.",
        "最多比對 5,000 張圖片的 90 度倍數旋轉及中央裁切，請逐一檢視。",
        "最多比较 5,000 张图片的 90 度倍数旋转及中心裁剪，请逐一检查。",
        "最大 5,000 枚を 90 度単位の回転と中央切り抜きで比較します。目視で確認してください。",
        "최대 5,000장을 90도 단위로 회전하고 가운데를 잘라 비교합니다. 직접 확인하세요.",
    ),
    "audio": ("Audio fingerprints", "音訊指紋", "音频指纹", "音声指紋", "오디오 지문"),
    "audio_hint": (
        "FFmpeg compares up to 12 s from the first 8 MiB of 10,000 files at most. Listen before deciding.",
        "需 FFmpeg，最多比對一萬個檔案，各取開頭 8 MiB 內前 12 秒，請先試聽。",
        "需 FFmpeg，最多比较一万个文件，各取开头 8 MiB 内前 12 秒，请先试听。",
        "FFmpeg で最大 1 万件の先頭 8 MiB から最初の 12 秒までを比較。必ず試聴してください。",
        "FFmpeg로 최대 1만 개의 파일에서 처음 8 MiB 중 최대 12초를 비교합니다. 직접 들어보세요.",
    ),
    "layout": ("Same folder layout", "相同資料夾結構", "相同文件夹结构", "同じフォルダー構成", "같은 폴더 구조"),
    "layout_row": ("{original} ↔ {copy} · {files} files", "{original} ↔ {copy} · {files} 個檔案",
                   "{original} ↔ {copy} · {files} 个文件", "{original} ↔ {copy} · {files} ファイル",
                   "{original} ↔ {copy} · 파일 {files}개"),
    "layout_hint": (
        "Read only. Compare relative names and structure. File sizes and contents may differ.",
        "唯讀。僅比對相對名稱和結構，檔案大小與內容可能不同。",
        "只读。仅比较相对名称和结构，文件大小与内容可能不同。",
        "読み取り専用。相対名と構成だけを比較します。サイズや内容は異なる場合があります。",
        "읽기 전용입니다. 상대 경로와 구조만 비교하며 크기와 내용은 다를 수 있습니다.",
    ),
    "layout_summary": ("{groups} layout matches.", "相同結構共 {groups} 組。", "相同结构共 {groups} 组。",
                       "同じ構成が {groups} 組。", "구조 일치 {groups}개 그룹."),
    "other_suffix": ("Same bytes, different extensions", "內容相同但副檔名不同", "内容相同但扩展名不同",
                     "内容が同じで拡張子が異なる", "내용이 같고 확장자가 다름"),
    "drive_stats": (
        "{label} · {groups} groups · {files} files · {size} including keepers",
        "{label} · {groups} 組 · {files} 個檔案 · 含保留檔共 {size}",
        "{label} · {groups} 组 · {files} 个文件 · 含保留文件共 {size}",
        "{label} · {groups} 組 · {files} ファイル · 保持分を含む {size}",
        "{label} · {groups}개 그룹 · 파일 {files}개 · 보관 파일 포함 {size}",
    ),
    "created": ("Earliest creation (when recorded)", "最早建立（需記錄時間）", "最早创建（需记录时间）",
                "作成日時が最古（記録時）", "가장 오래전에 생성됨(기록된 경우)"),
    "detail": ("Sharpest preview", "預覽最清晰", "预览最清晰", "最も鮮明なプレビュー",
               "가장 선명한 미리보기"),
    "detail_score": (
        "Edge detail {score} · Noise may inflate this score.",
        "邊緣細節 {score} · 雜訊可能使分數偏高。", "边缘细节 {score} · 噪点可能使分数偏高。",
        "輪郭の細かさ {score} · ノイズで高くなる場合があります。",
        "윤곽 세부 점수 {score} · 노이즈로 높아질 수 있습니다.",
    ),
}

STRINGS = {code: {"dupe_" + key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
