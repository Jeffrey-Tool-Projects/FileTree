"""History retention by age, daily increments, fast growth and its likely causes."""

_CAUSES = {
    "downloads": ("downloads", "下載內容", "下载内容", "ダウンロード", "다운로드"),
    "recordings": ("recordings", "錄影", "录像", "録画", "녹화"),
    "games": ("games", "遊戲", "游戏", "ゲーム", "게임"),
    "caches": ("caches", "快取", "缓存", "キャッシュ", "캐시"),
    "temporary": ("temporary files", "暫存檔", "临时文件", "一時ファイル", "임시 파일"),
    "development": ("development files", "開發檔案", "开发文件", "開発用ファイル", "개발 파일"),
    "ai_models": ("AI models", "AI 模型", "AI 模型", "AI モデル", "AI 모델"),
    "backups": ("backups", "備份", "备份", "バックアップ", "백업"),
    "virtual_disks": ("virtual disks", "虛擬磁碟", "虚拟磁盘", "仮想ディスク", "가상 디스크"),
    "new_folder": ("a new folder", "新資料夾", "新文件夹", "新しいフォルダー", "새 폴더"),
    "unknown": ("no recognised name", "無可辨識的名稱", "无可识别的名称", "名前から判断できません", "알 수 없는 이름"),
}

_LABELS = {
    "history_days": ("Keep scans for", "掃描保留期", "扫描保留期", "スキャンの保存期間", "스캔 보관 기간"),
    "history_days_keep": ("Until the size limit", "直到容量上限", "直到容量上限", "容量上限まで", "용량 한도까지"),
    "history_days_unit": ("days", "天", "天", "日", "일"),
    "history_days_tip": (
        "Older scans are removed after the next save; each folder's newest scan is always kept.",
        "下次儲存後移除較舊的掃描；每個資料夾最新的一次掃描一律保留。",
        "下次保存后移除较旧的扫描；每个文件夹最新的一次扫描始终保留。",
        "次の保存時に古いスキャンを削除します。各フォルダーの最新スキャンは常に残ります。",
        "다음 저장 후 오래된 스캔을 지웁니다. 각 폴더의 최신 스캔은 항상 남습니다."),
    "capacity_day": ("Largest daily increase: {change} on {day}", "單日最大增量：{day} 增加 {change}",
                     "单日最大增量：{day} 增加 {change}", "1 日の最大増加：{day} に {change}",
                     "하루 최대 증가: {day}에 {change}"),
    "capacity_growth": ("{folder} grew {change}; likely {cause} (name “{evidence}”)",
                        "{folder} 增加 {change}，可能原因：{cause}（依名稱「{evidence}」）",
                        "{folder} 增加 {change}，可能原因：{cause}（依名称“{evidence}”）",
                        "{folder} が {change} 増加。考えられる原因：{cause}（名前「{evidence}」）",
                        "{folder}이(가) {change} 증가, 예상 원인: {cause}(이름 “{evidence}”)"),
    "capacity_none": ("No fast-growing folder in this period.", "此期間沒有快速增長的資料夾。",
                      "此期间没有快速增长的文件夹。", "この期間に急増したフォルダーはありません。",
                      "이 기간에 빠르게 커진 폴더가 없습니다."),
    "capacity_temp_notice": ("Large temporary folder: {detail}", "暫存資料夾異常大：{detail}",
                             "临时文件夹异常大：{detail}", "一時フォルダーが大きくなっています：{detail}",
                             "임시 폴더가 큽니다: {detail}"),
    "capacity_surge_notice": ("Space came back soon after a clean-up: {detail}", "清理後空間很快又被占用：{detail}",
                              "清理后空间很快又被占用：{detail}", "整理後すぐに容量が戻りました：{detail}",
                              "정리 후 곧 공간이 다시 찼습니다: {detail}"),
    "insight_temp": ("{count} unusually large temporary folders", "{count} 個異常大的暫存資料夾",
                     "{count} 个异常大的临时文件夹", "{count} 個の大きな一時フォルダー", "큰 임시 폴더 {count}개"),
    **{f"capacity_cause_{key}": names for key, names in _CAUSES.items()},
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
