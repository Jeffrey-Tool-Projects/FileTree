"""Application attribution and growth views in all supported languages."""

_LABELS = {
    "storage_report": ("Breakdown and growth…", "用量明細與成長…", "用量明细与增长…", "内訳と増加量…",
                       "사용량 및 증가량…"),
    "storage_apps": ("Applications", "應用程式", "应用程序", "アプリ", "앱"),
    "storage_locations": ("Locations", "位置明細", "位置明细", "保存場所", "위치"),
    "storage_growth": ("Changes in 24 h", "近 24 小時變化", "近 24 小时变化", "24 時間の変化", "24시간 내 변화"),
    "storage_binary": ("Installation", "程式本體", "程序本体", "インストール", "설치 파일"),
    "storage_cache": ("Cache", "快取", "缓存", "キャッシュ", "캐시"),
    "storage_data": ("User data", "使用者資料", "用户数据", "ユーザーデータ", "사용자 데이터"),
    "storage_other": ("Other stores", "其他儲存區", "其他存储区", "その他の領域", "기타 저장소"),
    "storage_sdk": ("SDK / tools", "SDK／工具", "SDK／工具", "SDK・ツール", "SDK 및 도구"),
    "storage_docker": ("Container data", "容器資料", "容器数据", "コンテナー", "컨테이너 데이터"),
    "storage_wsl": ("WSL disk", "WSL 磁碟", "WSL 磁盘", "WSL ディスク", "WSL 디스크"),
    "storage_vm": ("Virtual disk", "虛擬磁碟", "虚拟磁盘", "仮想ディスク", "가상 디스크"),
    "storage_snapshot": ("VM snapshot", "虛擬機快照", "虚拟机快照", "仮想マシンのスナップショット", "VM 스냅샷"),
    "storage_cloud": ("Cloud sync", "雲端同步", "云同步", "クラウド同期", "클라우드 동기화"),
    "storage_models": ("AI models", "AI 模型", "AI 模型", "AI モデル", "AI 모델"),
    "storage_games": ("Games and updates", "遊戲與更新", "游戏和更新", "ゲームと更新", "게임 및 업데이트"),
    "storage_system": ("System / restore", "系統與還原資料", "系统与还原数据", "システム・復元", "시스템 및 복원"),
    "storage_kind": ("Category", "分類", "分类", "分類", "분류"),
    "storage_all": ("All locations", "所有位置", "所有位置", "すべての場所", "모든 위치"),
    "storage_details": ("View locations", "查看位置", "查看位置", "場所を表示", "위치 보기"),
    "storage_candidates": ("Review {count} suggestions…", "審查 {count} 項清理建議…", "审查 {count} 项清理建议…",
                           "候補 {count} 件を確認…", "제안 {count}개 검토…"),
    "storage_total": ("Attributed {size} · {count} apps", "已歸類 {size} · {count} 個應用程式",
                      "已分类 {size} · {count} 个应用程序", "分類済み {size} · {count} アプリ",
                      "분류된 용량 {size} · 앱 {count}개"),
    "storage_hint": (
        "Estimates by path. Each file counts under one location using the scan’s hard-link setting. "
        "Only current cleanup suggestions can go to review. Double-click an app to see its locations.",
        "依路徑推估，每個檔案只歸入一個位置，沿用掃描時的硬連結設定。只有目前的清理建議可送審。按兩下應用程式可查看位置。",
        "按路径估算，每个文件只归入一个位置，沿用扫描时的硬链接设置。只有当前清理建议可送审。双击应用程序可查看位置。",
        "パスに基づく推定です。スキャン時のハードリンク設定に従い、各ファイルを 1 か所に集計します。"
        "現在の整理候補のみ確認できます。アプリをダブルクリックして場所を表示します。",
        "경로 기반 추정치입니다. 하드 링크 설정에 따라 파일을 한 위치에만 집계합니다. "
        "현재 정리 제안만 검토할 수 있습니다. 앱을 두 번 클릭해 위치를 확인하세요."),
    "storage_history_hint": (
        "Named file sizes in each current folder, excluding subfolders. The root change includes missing folders. "
        "Review uses current suggestions, including a whole cache if it contains the folder.",
        "各列比較現有資料夾直屬檔案的原始大小，不含子資料夾。根目錄變化包含已消失的位置。"
        "送審以目前的清理建議為準，可能包含此位置所屬的整個快取資料夾。",
        "每行比较当前文件夹直属文件的原始大小，不含子文件夹。根目录变化包含已消失的位置。"
        "送审以当前清理建议为准，可能包含此位置所属的整个缓存文件夹。",
        "各行は現在のフォルダー直下のファイルの論理サイズです。全体の変化には削除された場所も含みます。"
        "確認対象は現在の候補で、上位のキャッシュ全体を含む場合があります。",
        "현재 폴더의 직접 포함 파일 크기만 비교합니다. 총 변화에는 사라진 폴더도 포함됩니다. "
        "현재 정리 제안에는 상위 캐시 전체가 포함될 수 있습니다."),
    "storage_period": ("{start} → {end} · Root {change}", "{start} → {end} · 根目錄 {change}",
                       "{start} → {end} · 根目录 {change}", "{start} → {end} · ルート {change}",
                       "{start} → {end} · 루트 {change}"),
    "storage_baseline": (
        "Needs two comparable complete scans saved in the last 24 hours for this folder.",
        "需要此資料夾在近 24 小時內儲存兩次設定相符的完整掃描。",
        "需要此文件夹在近 24 小时内保存两次设置相符的完整扫描。",
        "過去 24 時間以内に保存した同じ条件の完全スキャンが 2 件必要です。",
        "지난 24시간 동안 이 폴더에 대해 같은 설정으로 저장한 전체 스캔 2개가 필요합니다."),
    "storage_minimum": ("Minimum growth (MiB)", "最小增量（MiB）", "最小增量（MiB）", "最小増加量 (MiB)",
                        "최소 증가량 (MiB)"),
    "storage_increases": ("Growth only", "僅顯示增加", "仅显示增长", "増加のみ", "증가만"),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
