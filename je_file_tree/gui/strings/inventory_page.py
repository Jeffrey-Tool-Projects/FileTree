"""Window and offline report texts for path-free project and tool totals."""

from __future__ import annotations

_LABELS: dict[str, tuple[str, str, str, str, str]] = {
    "action_export_report_inventory": (
        "Project and tool usage without paths (HTML)…", "工程用量報表，隱藏路徑（HTML）…",
        "工程用量报表，隐藏路径（HTML）…", "プロジェクトとツールの使用量、パスなし（HTML）…",
        "경로를 뺀 프로젝트 및 도구 사용량(HTML)…"),
    "action_export_report_inventory_tip": (
        "Save totals and tool names without project names, paths or scan times",
        "匯出用量和工具名稱，省略專案名稱、路徑與掃描時間",
        "导出用量和工具名称，省略项目名称、路径与扫描时间",
        "使用量とツール名だけを保存し、プロジェクト名、パス、スキャン日時を省きます",
        "프로젝트 이름, 경로, 스캔 시각을 빼고 사용량과 도구 이름을 저장합니다"),
    "inv_title": ("Project and tool storage", "工程用量報表", "工程用量报表",
                  "プロジェクトとツールの使用量", "프로젝트 및 도구 저장 공간"),
    "inv_privacy": (
        "This report includes tool names, counts and exact sizes. It omits project names, paths and scan times.",
        "報表保留工具名稱、數量與精確用量，省略專案名稱、路徑與掃描時間。",
        "报表保留工具名称、数量与精确用量，省略项目名称、路径与扫描时间。",
        "ツール名、件数、正確な容量を記載し、プロジェクト名、パス、スキャン日時を省いています。",
        "도구 이름, 개수, 정확한 용량을 표시합니다. 프로젝트 이름, 경로, 스캔 시각은 생략합니다."),
    "inv_complete": ("Scan complete", "掃描完整", "扫描完整", "スキャン完了", "스캔 완료"),
    "inv_stopped": ("Scan stopped", "掃描已停止", "扫描已停止", "スキャン中止", "스캔 중지됨"),
    "inv_gaps": (
        "Only known usage is shown. Unread files and folders may add more, even when all folder counts are zero.",
        "只列已知用量。即使下列資料夾數都為零，仍可能有個別檔案未讀取。",
        "只列出已知用量。即使下列文件夹数均为零，仍可能有个别文件未读取。",
        "確認できた使用量のみを示します。以下のフォルダー数がすべてゼロでも、未読のファイルがあり得ます。",
        "확인한 용량만 표시합니다. 아래 폴더 수가 모두 0이어도 읽지 못한 파일이 있을 수 있습니다."),
    "inv_known": ("Known scan size", "掃描已知用量", "扫描已知用量", "スキャンで確認した容量", "확인한 전체 용량"),
    "inv_projects": ("Projects and managed stores", "專案與代管資料", "项目与托管数据",
                     "プロジェクトと管理データ", "프로젝트 및 관리 데이터"),
    "inv_tools": ("Developer tool storage", "開發工具用量", "开发工具用量",
                  "開発ツールの使用量", "개발 도구 사용량"),
    "inv_overlap": (
        "These are logical sizes. A tool store can be inside a project. Do not add the two totals.",
        "以上皆為邏輯大小。專案可能包含開發工具的資料，兩項用量請勿相加。",
        "以上均为逻辑大小。项目可能包含开发工具的数据，两项用量请勿相加。",
        "いずれも論理サイズです。ツールのデータがプロジェクトに含まれる場合があるため、合算しないでください。",
        "위 수치는 논리 크기입니다. 프로젝트에 도구 데이터가 포함될 수 있으므로 두 값을 더하지 마세요."),
    "inv_scope": (
        "Nested projects are counted individually. Only the outermost directories contribute to the sizes below.",
        "巢狀專案分別計數，容量只計最外層目錄，避免重複。",
        "嵌套项目分别计数，容量只计最外层目录，避免重复。",
        "入れ子のプロジェクトも個別に数え、容量は最上位ディレクトリのみを集計します。",
        "중첩 프로젝트는 각각 세지만 용량은 가장 바깥쪽 디렉터리만 합산합니다."),
    "inv_detected": ("Projects and stores found", "辨識出的專案與代管項目", "识别出的项目与托管项",
                     "検出したプロジェクトと保存領域", "발견한 프로젝트 및 저장소 수"),
    "inv_outer": ("Outermost directories", "最外層目錄數", "最外层目录数",
                  "最上位ディレクトリ数", "최상위 디렉터리 수"),
    "inv_disk": ("On disk (estimate)", "磁碟大小（估計）", "磁盘大小（估计）",
                 "ディスク上（推定）", "디스크 크기(추정)"),
    "inv_no_projects": (
        "No projects or managed stores were identified in the recorded data.",
        "已記錄的資料中沒有辨識出專案或代管資料。", "已记录的数据中没有识别出项目或托管数据。",
        "記録済みの範囲にプロジェクトや管理データは見つかりませんでした。",
        "기록된 범위에서 프로젝트나 관리 데이터를 찾지 못했습니다."),
    "inv_review": (
        "The current cleanup rules flag these items for review. Check the contents before estimating possible savings.",
        "這些項目符合本次清理規則。請逐項確認內容，再估算可釋出的空間。",
        "这些项目符合本次清理规则。请逐项确认内容，再估算可释放的空间。",
        "今回の整理ルールに基づく確認候補です。内容を確認してから、空けられる容量を見積もってください。",
        "현재 정리 규칙에 따른 검토 대상입니다. 내용을 확인한 뒤 확보할 수 있는 공간을 추산하세요."),
    "inv_no_review": (
        "Review estimates are unavailable because the scan stopped.",
        "掃描已停止，無法估算可審查容量。", "扫描已停止，无法估算可审查容量。",
        "スキャンを中止したため、確認候補の容量は算出できません。",
        "스캔을 중지하여 검토 대상 용량을 계산할 수 없습니다."),
    "inv_no_tools": (
        "No recognized tool stores were found in the recorded data.",
        "已記錄的資料中沒有辨識出工具儲存位置。", "已记录的数据中没有识别出工具存储位置。",
        "記録済みの範囲に既知のツールの保存領域は見つかりませんでした。",
        "기록된 범위에서 알려진 도구의 저장소를 찾지 못했습니다."),
    "inv_logical": ("Logical size", "邏輯大小", "逻辑大小", "論理サイズ", "논리 크기"),
    "inv_bars": (
        "Sorted by estimated disk space. The longest bar marks the largest tool. Nested stores count only once.",
        "按估計磁碟大小排序。最長的橫條代表用量最大的工具，巢狀儲存位置只計一次。",
        "按估计磁盘大小排序。最长的横条表示用量最大的工具，嵌套存储位置只计一次。",
        "推定ディスク使用量の大きい順です。最長の棒が最大値を示し、入れ子の保存領域は一度だけ数えます。",
        "디스크 사용량 추정치가 큰 순입니다. 가장 긴 막대가 최댓값이며 중첩 저장소는 한 번만 계산합니다."),
    "inv_total": ("All tools", "工具合計", "工具合计", "ツール合計", "도구 합계"),
    "inv_saved": ("Saved the inventory to {path}", "已將工程用量報表存到 {path}", "已将工程用量报表保存到 {path}",
                  "使用量レポートを {path} に保存しました", "사용량 보고서를 {path}에 저장했습니다"),
}
STRINGS: dict[str, dict[str, str]] = {
    language: {key: texts[index] for key, texts in _LABELS.items()}
    for index, language in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
