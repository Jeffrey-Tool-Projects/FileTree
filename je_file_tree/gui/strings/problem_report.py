"""The problem report and the notice that offers it."""

_LABELS = {
    "action_problem_report": ("Problem report…", "問題報告…", "问题报告…", "問題レポート…", "문제 보고서…"),
    "action_problem_report_tip": (
        "Show what FileTree recorded about errors, to read, copy or save; nothing is sent",
        "顯示 FileTree 記錄的錯誤，可閱讀、複製或儲存；不會傳送任何資料",
        "显示 FileTree 记录的错误，可阅读、复制或保存；不会发送任何数据",
        "FileTree が記録したエラーを表示します。確認、コピー、保存ができ、送信はされません",
        "FileTree가 기록한 오류를 표시합니다. 읽고 복사하거나 저장할 수 있으며 전송되지 않습니다",
    ),
    "problem_crashed": ("FileTree closed because of an error last time.", "上次 FileTree 因錯誤而關閉。",
                        "上次 FileTree 因错误而关闭。", "前回、FileTree はエラーで終了しました。",
                        "지난번에 FileTree가 오류로 종료되었습니다."),
    "problem_recorded": ("FileTree ran into an error and recorded it.", "FileTree 發生錯誤，已留下紀錄。",
                         "FileTree 发生错误，已留下记录。", "FileTree でエラーが発生し、記録されました。",
                         "FileTree에서 오류가 발생하여 기록했습니다."),
    "problem_view": ("View report", "檢視報告", "查看报告", "レポートを見る", "보고서 보기"),
    "problem_hint": (
        "This describes your copy of FileTree and the errors of its last runs. It stays on this computer until you "
        "share it. Read it first; you can edit the text.",
        "這份報告說明這個 FileTree 的版本與最近幾次執行的錯誤。資料只留在這台電腦，由你決定是否分享。"
        "分享前請先看過內容，也可以直接修改文字。",
        "这份报告说明这个 FileTree 的版本和最近几次运行的错误。数据只留在这台电脑上，由你决定是否分享。"
        "分享前请先看过内容，也可以直接修改文字。",
        "この FileTree の版と、最近の実行で起きたエラーをまとめたものです。共有するまで、このコンピューターの外には"
        "出ません。共有する前に内容を確認してください。文章は編集できます。",
        "이 FileTree의 버전과 최근 실행에서 발생한 오류를 정리한 내용입니다. 직접 공유하기 전에는 이 컴퓨터에만 "
        "남습니다. 공유하기 전에 내용을 확인하세요. 글은 수정할 수 있습니다.",
    ),
    "problem_private": ("Include file paths and names", "包含檔案路徑與名稱", "包含文件路径和名称",
                        "ファイルのパスと名前を含める", "파일 경로와 이름 포함"),
    "problem_private_tip": (
        "Also shows folders, file names, your account name and the computer's name",
        "一併顯示資料夾、檔名、使用者名稱與電腦名稱", "一并显示文件夹、文件名、用户名和计算机名",
        "フォルダー、ファイル名、アカウント名、コンピューター名も表示します",
        "폴더, 파일 이름, 계정 이름과 컴퓨터 이름도 표시합니다",
    ),
    "problem_private_off": (
        "Paths, file names and your account name are left out.", "已隱藏路徑、檔名與使用者名稱。",
        "已隐藏路径、文件名和用户名。", "パス、ファイル名、アカウント名は省かれています。",
        "경로, 파일 이름, 계정 이름은 제외되었습니다.",
    ),
    "problem_private_on": (
        "Paths, file names and your account name are included.", "內容包含路徑、檔名與使用者名稱。",
        "内容包含路径、文件名和用户名。", "パス、ファイル名、アカウント名が含まれています。",
        "경로, 파일 이름, 계정 이름이 포함되어 있습니다.",
    ),
    "problem_copy": ("Copy", "複製", "复制", "コピー", "복사"),
    "problem_copied": ("Copied.", "已複製。", "已复制。", "コピーしました。", "복사했습니다."),
    "problem_save": ("Save…", "儲存…", "保存…", "保存…", "저장…"),
    "problem_saved": ("Saved to {file}.", "已儲存至 {file}。", "已保存到 {file}。", "{file} に保存しました。",
                      "{file}에 저장했습니다."),
    "problem_issue": ("Open the report page", "開啟問題回報網頁", "打开问题反馈网页", "報告ページを開く",
                      "문제 보고 페이지 열기"),
    "problem_issue_tip": (
        "Opens GitHub in your browser. Nothing is filled in for you: paste the report yourself.",
        "在瀏覽器開啟 GitHub。不會自動帶入內容，請自行貼上報告。",
        "在浏览器打开 GitHub。不会自动带入内容，请自行粘贴报告。",
        "ブラウザーで GitHub を開きます。内容は自動では入力されないので、レポートを貼り付けてください。",
        "브라우저에서 GitHub를 엽니다. 내용은 자동으로 입력되지 않으므로 보고서를 직접 붙여 넣으세요.",
    ),
    "text_filter": ("Text files (*.txt)", "文字檔案 (*.txt)", "文本文件 (*.txt)", "テキストファイル (*.txt)",
                    "텍스트 파일 (*.txt)"),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
