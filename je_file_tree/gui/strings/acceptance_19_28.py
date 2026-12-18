"""Texts added while closing the stage 19–28 acceptance items (native Recycle Bin undo and others)."""

_LABELS = {
    "undo_status_failed": ("Not restored", "未復原", "未恢复", "復元されませんでした", "복원되지 않음"),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
