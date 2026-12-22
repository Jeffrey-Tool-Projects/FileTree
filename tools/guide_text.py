"""Chapters and captions of the two feature videos (Traditional Chinese, as before).

Every scene lasts six seconds and the website links to the start of each chapter, so chapters keep their number of
scenes. ``OVERVIEW`` names the scenes that also make up the short version.
"""

from __future__ import annotations

LANGUAGE = "zh-TW"
FULL_TITLE, OVERVIEW_TITLE = "FileTree 完整功能教學", "FileTree 功能總覽"
SITE = "https://jeffrey-tool-projects.github.io/FileTree/zh-TW/"
SHORT_SITE = "jeffrey-tool-projects.github.io/FileTree"
DEMO_DATA = "示範資料"

# chapter -> scene -> headline and sentence
CHAPTERS: tuple[tuple[str, dict[str, tuple[str, str]]], ...] = (
    ("開始使用", {
        "title": ("FileTree", "找出磁碟空間用在哪裡"),
        "package": ("下載免安裝版", "下載 Windows 免安裝版，完整解壓縮後執行 FileTree.exe。"),
        "choose_place": ("選擇要掃描的位置", "點首頁的磁碟或資料夾就會開始掃描，也可以按 Ctrl + O 選擇其他資料夾。"),
        "overview": ("先看掃描總覽", "長條依大小列出占用最多的資料夾，下方是磁碟已用的空間。"),
        "contents": ("打開資料夾", "按兩下資料夾，就能一層一層查看裡面的檔案和大小。"),
        "unread": ("檢查無法讀取的項目", "「無法讀取」會列出沒掃描到的位置和原因，這些空間不會算進總計。"),
    }),
    ("找出大檔案", {
        "chart": ("用方塊圖找出大檔案", "方塊越大，檔案占用的空間越多，顏色代表檔案類型。"),
        "largest": ("從最大的檔案開始", "先看檔名、路徑和「可否刪除」，再決定要保留哪些檔案。"),
        "types": ("依檔案類型加總", "「檔案類型」會把相同副檔名的檔案加總，顯示容量占比。"),
        "age": ("依修改時間分組", "看看哪些檔案很久沒有更新，哪些是最近才增加的。"),
        "search": ("搜尋整個掃描結果", "按 Ctrl + F，輸入部分檔名，符合的檔案會立刻列出來。"),
        "conditions": ("加上大小和類型條件", "這組條件只會列出超過 3 GB 的 ZIP 壓縮檔和 ISO 映像檔。"),
        "matches": ("查看搜尋結果", "結果依大小排列，也會列出完整路徑和可否刪除的說明。"),
        "preview": ("預覽檔案內容", "選取檔案後開啟詳細資訊，可以直接預覽圖片和文字。"),
    }),
    ("比對重複檔案與分析媒體", {
        "duplicates": ("找出重複檔案", "選擇比對方式和最小檔案大小，內容完全相同的檔案會列在同一組。"),
        "copies": ("並排比較兩份檔案", "核對路徑、大小和修改時間，再決定要保留哪一份。"),
        "similar": ("找出相似的照片", "相似的照片內容可能不同，請先預覽再決定是否移除。"),
        "media": ("統計圖片與影片", "開啟「圖片與影片大小」，查看每種解析度占用多少空間。"),
        "media_files": ("查看個別檔案", "選取一組結果，按「查看檔案」，就能檢查組內的每個檔案。"),
        "media_groups": ("依片長或編碼分組", "換一種分組方式，找出太長或編碼較舊的影片。"),
    }),
    ("檢查應用程式與開發工具", {
        "programs": ("已安裝的程式和遊戲", "列出每個程式占用的空間，也可以依磁碟機篩選。"),
        "leftovers": ("可能的殘留資料", "這些資料夾找不到對應的程式，移除前請先確認是否還要使用。"),
        "models": ("AI 模型與快取", "列出本機模型和快取占用的空間，確認用途後再送審。"),
        "git": ("Git 儲存庫與工作樹", "找出很久沒用的工作樹，處理前先確認有沒有未保存的工作。"),
        "dev_tools": ("開發工具的快取", "列出各工具占用的空間，並提供工具本身的查看和清理指令。"),
    }),
    ("規劃與確認清理", {
        "cleanup": ("智慧清理", "把可以檢查的檔案分組，列出位置、大小和建議的原因。"),
        "risk": ("依風險篩選", "先從低風險的快取開始，不確定用途的項目就保留。"),
        "target": ("設定要釋放多少空間", "開啟「釋放空間」，選「自訂大小」，輸入需要的容量。"),
        "estimate": ("勾選並試算", "勾選幾個項目，馬上看到預估能清出多少空間。"),
        "closing": ("試算不會刪除檔案", "勾選只會更新估計值，按「關閉」離開，檔案都還在。"),
        "queue": ("加入待審清單", "把要處理的檔案先收集起來，全部確認後再一起送審。"),
        "review": ("逐項核對", "核對檔名、完整路徑和大小，取消勾選要保留的項目。"),
        "question": ("最後再確認一次", "按「移到資源回收筒」才會移動，本次示範沒有移除任何檔案。"),
        "bin": ("查看資源回收筒", "移入資源回收筒的檔案仍占用空間，可以先看看裡面有什麼。"),
        "restore": ("還原誤移的檔案", "找到檔案後開啟系統資源回收筒，選「還原」就能放回原處。"),
        "rescan": ("重新掃描", "按 F5 重新掃描，或按 Ctrl + F5 只重新掃描選取的資料夾。"),
    }),
    ("比較用量與匯出報表", {
        "export_json": ("儲存這次的掃描", "選「檔案」裡的「匯出」，存成 JSON 檔，供下次比較。"),
        "compare": ("和先前的掃描比較", "開啟之前儲存的掃描，查看哪些資料夾變大或變小。"),
        "growth": ("找出變大的資料夾", "下載資料夾四週內從 4.1 GB 增加到 29.6 GB。"),
        "history": ("追蹤長期變化", "「掃描歷史」會畫出每次掃描的大小，看出何時開始快速增加。"),
        "reports": ("匯出報表", "可以匯出 CSV、Excel 或 HTML 報表，整理資料或給其他人查看。"),
        "csv": ("開啟檔案清單", "按 Shift + F3 開啟 CSV 清單，不必重新掃描就能查看。"),
    }),
    ("監控磁碟與設定排程", {
        "volumes": ("磁碟可用空間與預估", "累積用量紀錄後，就能預估每個磁碟何時會滿。"),
        "disks": ("實體磁碟健康狀態", "查看溫度、使用時數、分割區，以及裝置回報的健康狀態。"),
        "budgets": ("設定資料夾用量上限", "超過上限時會提醒你，不會阻止存檔，也不會刪除檔案。"),
        "schedule": ("定期掃描", "選擇資料夾和間隔時間，定期掃描並提醒，不會自動刪檔。"),
        "tasks": ("背景工作", "在這裡查看正在執行的工作和進度，也可以暫停或停止。"),
        "remote": ("掃描遠端電腦", "填入主機、帳號和資料夾，透過 SSH 讀取遠端電腦的用量。"),
        "computers": ("比較多台電腦", "加入各台電腦匯出的掃描檔，並排比較每個資料夾的大小。"),
    }),
    ("自訂工作區", {
        "presets": ("儲存常用的掃描設定", "把路徑和掃描選項存成一組，下次載入後就能直接掃描。"),
        "templates": ("工作區範本", "儲存目前開啟的分頁，下次一次全部開啟。"),
        "settings": ("調整外觀和語言", "按 Ctrl 加逗號開啟設定，調整主題、文字大小和語言。"),
        "low_memory": ("低記憶體模式", "掃描很大的磁碟時，從「選項」選單開啟，減少記憶體用量。"),
        "palette": ("快速找到功能", "按 Ctrl + K，輸入功能名稱，按 Enter 就會執行。"),
        "end": ("下載 FileTree", "掃描 QR Code 前往繁體中文網站"),
    }),
)
OVERVIEW = ("title", "choose_place", "overview", "chart", "largest", "conditions", "duplicates", "media", "programs",
            "cleanup",
            "estimate", "review", "export_json", "budgets", "schedule", "end")
SCENES = tuple(name for _title, scenes in CHAPTERS for name in scenes)
CAPTIONS = {name: text for _title, scenes in CHAPTERS for name, text in scenes.items()}
# Whole sentences for the subtitles of the two scenes whose picture only holds a title.
SUBTITLES = {"title": "FileTree 會列出每個檔案和資料夾的大小，幫你找出磁碟空間用在哪裡。",
             "end": "掃描 QR Code 前往繁體中文網站，下載 FileTree。"}
