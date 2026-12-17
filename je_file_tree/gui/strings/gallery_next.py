"""Localized controls and feedback."""

_LABELS = {
    "gallery_animation": ("Animation detected", "偵測到動畫", "检测到动画", "アニメーション検出", "애니메이션 감지"),
    "gallery_grid": (
        "Thumbnails",
        "縮圖模式",
        "缩略图模式",
        "サムネイル",
        "썸네일",
    ),
    "gallery_table": (
        "List",
        "清單模式",
        "列表模式",
        "一覧",
        "목록",
    ),
    "gallery_details": (
        "Details / Compare two",
        "詳細資訊／比較兩項",
        "详细信息／比较两项",
        "詳細・2件を比較",
        "세부 정보 / 두 항목 비교",
    ),
    "property_ratio": (
        "Aspect ratio",
        "長寬比",
        "宽高比",
        "縦横比",
        "화면비",
    ),
    "property_taken": (
        "Taken",
        "拍攝日期",
        "拍摄日期",
        "撮影日",
        "촬영일",
    ),
    "property_camera": (
        "Camera",
        "相機",
        "相机",
        "カメラ",
        "카메라",
    ),
    "property_colour": (
        "Colour",
        "色彩",
        "色彩",
        "色空間",
        "색상",
    ),
    "property_alpha": (
        "Transparency",
        "透明度",
        "透明度",
        "透過",
        "투명도",
    ),
    "property_frames": (
        "Frames",
        "幀數",
        "帧数",
        "フレーム数",
        "프레임 수",
    ),
    "property_video": (
        "Video",
        "影像編碼",
        "视频编码",
        "映像",
        "비디오",
    ),
    "property_audio": (
        "Audio",
        "音訊編碼",
        "音频编码",
        "音声",
        "오디오",
    ),
    "property_bitrate": (
        "Bit rate",
        "位元率",
        "比特率",
        "ビットレート",
        "비트 전송률",
    ),
    "property_duration": (
        "Duration",
        "片長",
        "时长",
        "再生時間",
        "길이",
    ),
    "property_hdr": (
        "HDR",
        "HDR",
        "HDR",
        "HDR",
        "HDR",
    ),
    "property_fps": (
        "FPS",
        "FPS",
        "FPS",
        "FPS",
        "FPS",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
