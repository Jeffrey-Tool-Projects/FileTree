"""Localized controls and feedback."""

_LABELS = {
    "storage_runtime": (
        "Runtime",
        "執行環境",
        "运行环境",
        "ランタイム",
        "런타임",
    ),
    "storage_game_update": (
        "Game updates",
        "遊戲更新",
        "游戏更新",
        "ゲーム更新",
        "게임 업데이트",
    ),
    "usage_period": (
        "Compare scans",
        "比較掃描期間",
        "比较扫描时段",
        "比較期間",
        "비교 기간",
    ),
    "usage_days": (
        "Last {n} days",
        "最近 {n} 天",
        "最近 {n} 天",
        "直近 {n} 日間",
        "최근 {n}일",
    ),
    "usage_custom": (
        "Custom dates",
        "自訂日期",
        "自定义日期",
        "日付を指定",
        "사용자 지정 날짜",
    ),
    "usage_from": (
        "From",
        "起始日",
        "开始日期",
        "開始日",
        "시작일",
    ),
    "usage_to": (
        "Through",
        "結束日",
        "结束日期",
        "終了日",
        "종료일",
    ),
    "usage_images": (
        "Images {size}",
        "映像檔 {size}",
        "镜像 {size}",
        "イメージ {size}",
        "이미지 {size}",
    ),
    "usage_containers": (
        "Containers {size}",
        "容器 {size}",
        "容器 {size}",
        "コンテナ {size}",
        "컨테이너 {size}",
    ),
    "usage_volumes": (
        "Volumes {size}",
        "磁碟區 {size}",
        "卷 {size}",
        "ボリューム {size}",
        "볼륨 {size}",
    ),
    "usage_install": (
        "Installation path",
        "安裝位置",
        "安装位置",
        "インストール先",
        "설치 위치",
    ),
    "usage_ranking": (
        "Apps by net change", "應用程式淨增減排行", "应用净变化排名", "アプリ別の純増減順", "앱별 순증감 순위",
    ),
    "usage_growth": (
        "Folder growth",
        "資料夾增減",
        "文件夹增减",
        "フォルダー増減",
        "폴더 증감",
    ),
    "usage_unmatched": (
        "Installation not seen",
        "未找到安裝位置",
        "未找到安装位置",
        "インストール先未確認",
        "설치 위치 미확인",
    ),
    "usage_unmatched_filter": (
        "Profiles without a matching installation",
        "只顯示未對應到安裝位置的設定檔",
        "仅显示未匹配安装位置的配置",
        "インストール先が不明のプロファイルのみ",
        "설치 위치가 확인되지 않은 프로필만",
    ),
    "usage_app_hint": (
        "Growth covers visible folders by current app, using logical sizes. A missing installation may be "
        "outside this scan. Check before removing anything.",
        "依現有資料夾歸屬統計邏輯大小增減。找不到安裝位置可能因掃描範圍不足，請先確認用途再清理。",
        "按当前文件夹归属统计逻辑大小增减。安装位置可能在扫描范围外，清理前请确认。",
        "現在のフォルダー別の論理サイズの増減です。インストール先はスキャン範囲外の可能性があります。削除前に確認してください。",
        "현재 폴더의 논리 크기 증감입니다. 설치 위치가 검사 범위 밖일 수 있으므로 삭제 전에 확인하세요.",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
