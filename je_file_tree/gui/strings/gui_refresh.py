"""Texts of the 2026-12-22 interface rework: the space strip, the results header and the page hints."""

_LABELS = {
    "strip_name": ("Where the space is", "空間分布", "空间分布", "容量の内訳", "공간 분포"),
    "strip_rest": ("{count} smaller entries", "其他 {count} 個較小的項目", "其他 {count} 个较小的项目",
                   "その他の小さい {count} 項目", "그 밖의 작은 항목 {count}개"),
    "strip_open": ("Click to open", "按一下即可開啟", "单击即可打开", "クリックで開く", "클릭하여 열기"),
    "nav_more": ("More pages", "更多頁面", "更多页面", "その他のページ", "더 많은 페이지"),
    "nav_more_tip": ("Pages kept out of this list. Right-click a page to show, hide or pin it.",
                     "沒有列在這裡的頁面。在頁面上按右鍵可以顯示、隱藏或釘選。",
                     "没有列在这里的页面。在页面上右键单击可以显示、隐藏或置顶。",
                     "この一覧に出ていないページです。ページを右クリックすると表示、非表示、ピン留めができます。",
                     "이 목록에 없는 페이지입니다. 페이지를 마우스 오른쪽 단추로 클릭하면 "
                     "표시, 숨김, 고정할 수 있습니다."),
    "task_none": ("No background tasks. Scans, analyses and searches appear here while they run.",
                  "目前沒有背景工作。掃描、分析與搜尋執行時會列在這裡。",
                  "目前没有后台任务。扫描、分析与搜索运行时会列在这里。",
                  "バックグラウンド作業はありません。スキャン、分析、検索の実行中はここに表示されます。",
                  "백그라운드 작업이 없습니다. 스캔, 분석, 검색이 실행되는 동안 여기에 표시됩니다."),
    "media_empty": ("Choose “{button}” to list pictures and videos by resolution and size.",
                    "按「{button}」，依解析度與大小列出圖片和影片。",
                    "点击“{button}”，按分辨率与大小列出图片和视频。",
                    "「{button}」を選ぶと、画像と動画を解像度とサイズ別に一覧表示します。",
                    "‘{button}’를 선택하면 사진과 동영상을 해상도와 크기별로 표시합니다."),
    "note_how": ("How these figures come about", "這些數字怎麼來的", "这些数字怎么来的", "この数値の求め方",
                 "이 수치가 나온 방법"),
    "owners_enable": ("To see who owns the files, turn on Options → Capture Windows file owners and scan again.",
                      "想知道檔案屬於誰，請開啟「選項 → 記錄 Windows 檔案擁有者」，再掃描一次。",
                      "想知道文件属于谁，请开启“选项 → 记录 Windows 文件所有者”，再扫描一次。",
                      "ファイルの所有者を見るには、「オプション → Windows ファイル所有者を記録」をオンにして、"
                      "もう一度スキャンします。",
                      "파일 소유자를 보려면 ‘옵션 → Windows 파일 소유자 기록’을 켜고 다시 스캔하세요."),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
