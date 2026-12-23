"""Localized texts for putting items of the Recycle Bin back where they came from."""

_LABELS = {
    "put_back_button": (
        "Put back…", "放回原位…", "放回原位…", "元の場所に戻す…", "원래 위치로 복원…"),
    "put_back_tip": (
        "Put the selected items back where they were deleted from. Nothing that is there now is overwritten.",
        "把選取的項目放回刪除前的位置。不會覆寫那裡現有的項目。",
        "把选中的项目放回删除前的位置。不会覆盖那里现有的项目。",
        "選択した項目を削除前の場所に戻します。そこに今あるものは上書きしません。",
        "선택한 항목을 삭제하기 전 위치로 되돌립니다. 그곳에 있는 항목은 덮어쓰지 않습니다."),
    "put_back_checking": (
        "Checking the selected items…", "正在核對選取的項目…", "正在核对选中的项目…",
        "選択した項目を確認しています…", "선택한 항목을 확인하는 중…"),
    "put_back_running": (
        "Putting the items back…", "正在放回項目…", "正在放回项目…", "項目を元の場所に戻しています…",
        "항목을 되돌리는 중…"),
    "put_back_title": (
        "Put items back", "放回原位", "放回原位", "元の場所に戻す", "원래 위치로 복원"),
    "put_back_action": (
        "Put back", "放回原位", "放回原位", "元に戻す", "복원"),
    "put_back_question": (
        "Items to put back where they were deleted from: {count}\n{names}",
        "以下 {count} 個項目會放回刪除前的位置：\n{names}",
        "以下 {count} 个项目会放回删除前的位置：\n{names}",
        "次の {count} 個の項目を削除前の場所に戻します:\n{names}",
        "다음 {count}개 항목을 삭제하기 전 위치로 되돌립니다:\n{names}"),
    "put_back_refused": (
        "Items that cannot be put back: {count}\n{names}",
        "以下 {count} 個項目無法放回：\n{names}",
        "以下 {count} 个项目无法放回：\n{names}",
        "次の {count} 個の項目は戻せません:\n{names}",
        "다음 {count}개 항목은 되돌릴 수 없습니다:\n{names}"),
    "put_back_protected": (
        "These places belong to the system or to programs: {count}\n{names}\n\nPut the items back there anyway?",
        "其中 {count} 個位置屬於系統或程式：\n{names}\n\n仍要放回那裡嗎？",
        "其中 {count} 个位置属于系统或程序：\n{names}\n\n仍要放回那里吗？",
        "そのうち {count} 個の場所はシステムまたはプログラムのものです:\n{names}\n\nそれでも戻しますか？",
        "그중 {count}개 위치는 시스템이나 프로그램에 속합니다:\n{names}\n\n그래도 되돌리시겠습니까?"),
    "put_back_limit": (
        "Choose at most {count} items at a time.", "一次最多選取 {count} 個項目。", "一次最多选取 {count} 个项目。",
        "一度に選択できるのは {count} 個までです。", "한 번에 최대 {count}개까지 선택하세요."),
    "put_back_done": (
        "Put back: {restored}. Not put back: {failed}.", "已放回 {restored} 個，未放回 {failed} 個。",
        "已放回 {restored} 个，未放回 {failed} 个。", "{restored} 個を戻しました。戻せなかった項目: {failed} 個。",
        "{restored}개를 되돌렸습니다. 되돌리지 못한 항목: {failed}개."),
    "put_back_reason_no_record": (
        "there is no record of where it came from", "沒有原位置的紀錄", "没有原位置的记录",
        "元の場所の記録がありません", "원래 위치의 기록이 없습니다"),
    "put_back_reason_unusable": (
        "its original path cannot be used", "原位置的路徑無法使用", "原位置的路径无法使用",
        "元の場所のパスを使用できません", "원래 위치의 경로를 사용할 수 없습니다"),
    "put_back_reason_occupied": (
        "something with this name is there now", "那裡已有同名的項目", "那里已有同名的项目",
        "同じ名前の項目が既にあります", "같은 이름의 항목이 이미 있습니다"),
    "put_back_reason_parent_gone": (
        "its original folder no longer exists", "原本的資料夾已不存在", "原来的文件夹已不存在",
        "元のフォルダーがもうありません", "원래 폴더가 더 이상 없습니다"),
    "put_back_reason_twice": (
        "another selected item goes to the same place", "另一個選取的項目也要放回同一位置",
        "另一个选中的项目也要放回同一位置", "選択した別の項目と戻す場所が同じです",
        "선택한 다른 항목과 되돌릴 위치가 같습니다"),
    "put_back_reason_changed": (
        "it changed after this list was read", "讀取清單後項目已變更", "读取列表后项目已更改",
        "一覧の読み取り後に変更されました", "목록을 읽은 뒤에 변경되었습니다"),
    "journal_reason_put_back": (
        "Put back from the Recycle Bin", "從資源回收筒放回", "从回收站放回", "ごみ箱から元に戻す", "휴지통에서 복원"),
}
STRINGS: dict[str, dict[str, str]] = {
    language: {key: texts[index] for key, texts in _LABELS.items()}
    for index, language in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
