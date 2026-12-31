"""What the window and the console share about scan reports: their texts and the Excel writer. No Qt.

``openpyxl`` is loaded by the first Excel export, on its worker: importing it took 0.33 s of the window's
1.05 s of imports at every start (native Windows, 2026-11-26). The texts are loaded only when a report is
written, so the other console commands stay free of the window's string tables.
"""

from __future__ import annotations

from collections.abc import Callable
import io
from os import PathLike
import re
import threading

from je_file_tree.core.analysis import AGES, CATEGORIES
from je_file_tree.core.export import spreadsheet_text, write_bytes
from je_file_tree.core.report import Cell, Report, ReportCancelledError, check_cancel
from je_file_tree.core.report_page import PAGE_LABELS

LANGUAGES = ("en", "zh-TW", "zh-CN", "ja", "ko")
_XML_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_CELL_LIMIT = 32767
_EXACT_INTEGER_LIMIT = 10**15
_LABELS = {
    "title": "report_title", "note": "report_note", "path": "column_path", "bytes": "report_bytes",
    "allocated": "report_allocated", "files": "column_files", "folders": "column_folders",
    "modified": "column_modified", "problem": "column_problem", "created": "report_created",
    "reference": "report_reference", "coverage": "project_coverage", "incomplete": "project_partial",
    "recorded": "project_recorded", "skipped": "report_skipped", "denied": "report_denied",
    "pending": "report_pending", "notes": "report_notes", "summary": "report_summary", "field": "report_field",
    "value": "report_value", "top_folders": "report_top_folders", "largest": "tab_largest",
    "types": "tab_types", "categories": "report_categories", "type": "column_type",
    "age": "column_age", "ages": "tab_age", "no_extension": "no_extension",
    "accounted_bytes": "column_accounted_size", "accounted_allocated": "column_accounted_allocated",
    "name": "column_name", "size": "column_size", "share": "column_share", "on_disk": "column_allocated",
    "treemap": "chart_treemap", "page_trail": "page_trail", "page_no_script": "page_no_script"}


def report_labels(language: str, text: Callable[[str], str]) -> dict[str, str]:
    """Every text a report needs, read through ``text`` (the window's ``tr`` or ``console_labels``' table)."""
    names = {**_LABELS, **{"category_" + key: "category_" + key for key in CATEGORIES},
             **{"age_" + key: "age_" + key for key in AGES},
             **{key: key for key in PAGE_LABELS if key.startswith("page_")}}
    return {"language": language, **{key: text(name) for key, name in names.items()}}


def console_labels(language: str) -> dict[str, str]:
    """The same texts without a window; the string tables are plain dictionaries, so this imports no Qt."""
    from je_file_tree.gui.strings import STRINGS  # noqa: PLC0415 - only for a report

    return report_labels(language, STRINGS[language].__getitem__)


def inventory_labels(language: str, text: Callable[[str], str] | None = None) -> dict[str, str]:
    """Capture all project and tool headings for the writer without requiring a Qt application."""
    from je_file_tree.gui.strings import STRINGS  # noqa: PLC0415 - loaded only on demand

    names = ("project_partial", "report_skipped", "report_denied", "report_pending", "project_generated",
             "project_git", "project_other", "project_review_size", "project_reviewable", "dev_tools_tool",
             "dev_tools_stores")
    catalogue = STRINGS[language]
    get = text or catalogue.__getitem__
    return {"language": language, **{key: get(key) for key in names},
            **{key: get(key) for key in catalogue if key.startswith("inv_") and key != "inv_saved"}}


def change_labels(language: str) -> dict[str, str]:
    """Return comparison texts without importing Qt or changing the active window's language."""
    from je_file_tree.gui.strings import STRINGS  # noqa: PLC0415 - loaded only on demand

    fields = ("column_before", "column_change", "column_path", "changes_new", "changes_gone", "changes_whole_scan",
              "changes_unknown_time", "report_bytes", "multi_roots", "tab_changes", "saved_path", "saved_depth",
              "saved_after", "saved_all_levels", "saved_minimum", "saved_breakdown_hint", "saved_matches",
              "budget_limit", "budget_status", "budget_over", "budget_within", "budget_excess", "budget_unknown",
              "budget_reason_incomplete", "budget_reason_linked", "budget_reason_not_folder", "saved_limit_stats")
    texts = STRINGS[language]
    return {"language": language, **{field: texts[field] for field in fields},
            **{key: value for key, value in texts.items() if key.startswith(("delta_", "saved_kind"))}}


def _excel_value(value: Cell) -> Cell:
    if isinstance(value, int) and abs(value) < _EXACT_INTEGER_LIMIT:
        return value
    text = _XML_CONTROL.sub(lambda match: f"\\x{ord(match[0]):02x}", str(value))
    return spreadsheet_text(text)[:_CELL_LIMIT]


def write_xlsx(report: Report, target: str | PathLike[str], *, cancel: threading.Event | None = None) -> int:
    """Atomically write six sheets with byte/count numbers, escaped text and bounded cell lengths."""
    from openpyxl import Workbook  # noqa: PLC0415 - loaded on first use

    cancel = cancel if cancel is not None else threading.Event()
    workbook, count, content = Workbook(), 0, io.BytesIO()
    workbook.remove(workbook.active)
    try:
        for number, table in enumerate(report.tables, 1):
            check_cancel(cancel)
            title = re.sub(r"[\\/*?:\[\]]", "_", table.title).strip("'")
            sheet = workbook.create_sheet((f"{number} " + title)[:31])
            sheet.freeze_panes = "A4"
            sheet.append([_excel_value(report.title)])
            sheet.append([_excel_value(f"{table.title} ({len(table.rows)} / {table.count})")])
            sheet.append([_excel_value(header) for header in table.header])
            for row in table.rows:
                check_cancel(cancel)
                sheet.append([_excel_value(value) for value in row])
                count += 1
            sheet.auto_filter.ref = f"A3:{sheet.cell(3, len(table.header)).column_letter}{sheet.max_row}"
            _style_sheet(sheet, cancel)
        check_cancel(cancel)
        workbook.save(content)
        check_cancel(cancel)
    finally:
        workbook.close()
    write_bytes(target, content.getvalue(), cancel=cancel, cancelled=ReportCancelledError)
    return count


def _style_sheet(sheet, cancel: threading.Event) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill  # noqa: PLC0415 - loaded on first use

    for cell in sheet[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24466B")
    for column in sheet.columns:
        letter = column[0].column_letter
        sheet.column_dimensions[letter].width = min(72, max(18, max(len(str(cell.value or ""))
                                                                   for cell in column[:60]) + 2))
    for row in sheet.iter_rows(min_row=4):
        check_cancel(cancel)
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(cell.value, str):
                cell.data_type = "s"
            elif isinstance(cell.value, int):
                cell.number_format = "#,##0"
