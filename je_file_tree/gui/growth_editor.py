"""Keep source lines intact when displaying sparse build limits."""

from __future__ import annotations

import re
import sys

from PySide6.QtCore import QMimeData
from PySide6.QtGui import QFont, QTextBlock, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import QPlainTextEdit

from je_file_tree.core.formatting import format_count
from je_file_tree.core.growth_input import MAX_LIMIT_BYTES
from je_file_tree.gui.i18n import tr

# 200,000 empty lines took 474 ms to insert on Windows. A counted label took 1.35 ms.
# A leading newline keeps the label separate from any existing rule when pasting.
_FOLD_AT = 32_768
_BLANKS = re.compile(r"(?<=\n)\n{256,}")
_MARKER = re.compile(r"^… [^\n]{1,96} …$", re.MULTILINE)
_LINES = QTextFormat.Property.UserProperty


def _label(count: int) -> str:
    return "… " + tr("growth_blanks", count=format_count(count)) + " …"


def _insert(cursor: QTextCursor, text: str) -> None:
    if len(text) < _FOLD_AT or text.count("\n") < _FOLD_AT:
        cursor.insertText(text)
        return
    plain = QTextCharFormat()
    cursor.beginEditBlock()
    try:
        previous = 0
        for match in _BLANKS.finditer(text):
            count = match.end() - match.start()
            marker = QTextCharFormat()
            marker.setProperty(_LINES, count)
            cursor.insertText(text[previous:match.start()], plain)
            cursor.insertText(_label(count), marker)
            cursor.insertText("\n", plain)
            previous = match.end()
        cursor.insertText(text[previous:], plain)
    finally:
        cursor.endEditBlock()


def _hidden(block: QTextBlock, label: str) -> int:
    # The character format survives undo. Pasted text and a path that looks like a label
    # have no such property. Selecting just the name of a path cannot expand it either.
    if block.text() != label:
        return 0
    count = block.begin().fragment().charFormat().intProperty(_LINES)
    return count - 1 if count > 1 and label == _label(count) else 0


class LimitEditor(QPlainTextEdit):
    """Show long blank runs as counted lines in large drafts. Export their original text."""

    def __init__(self) -> None:
        super().__init__()
        self._offsets: list[tuple[int, int]] = []
        # On Windows, finding a fallback for the first emoji in a path took 275 ms.
        # Listing the fallback on this editor took 6 ms and leaves the application font unchanged.
        if sys.platform == "win32":
            font = QFont()
            font.setFamilies([*self.font().families(), "Segoe UI Emoji"])
            self.setFont(font)

    def _expand(self, shown: str, first: int = 0) -> tuple[str, list[tuple[int, int]]]:
        if "… " not in shown:
            return shown, []
        offsets = []
        pieces = []
        previous = hidden = index = 0
        for match in _MARKER.finditer(shown):
            prefix = shown[previous:match.start()]
            index += prefix.count("\n")
            pieces.append(prefix)
            extra = _hidden(self.document().findBlockByNumber(first + index), match[0])
            if extra and hidden + extra <= MAX_LIMIT_BYTES:
                hidden += extra
                offsets.append((index + 1 + hidden, hidden))
                pieces.append("\n" * extra)
            else:
                pieces.append(match[0])
            previous = match.end()
        pieces.append(shown[previous:])
        return "".join(pieces), offsets

    def source(self) -> str:
        """Read the draft. Qt's toPlainText changes non-breaking spaces in paths to ordinary spaces."""
        raw = self.document().toRawText().replace("\u2029", "\n")
        text, self._offsets = self._expand(raw)
        return text

    def source_block(self, line: int) -> QTextBlock:
        """Find the editable block for an original line of the last validated draft."""
        shift = 0
        for end, hidden in self._offsets:
            if line <= end:
                break
            shift = hidden
        return self.document().findBlockByNumber(line - shift - 1)

    def load(self, text: str, *, undoable: bool = False) -> None:
        """Replace a checked, normalized source file as a single undoable edit or initial content."""
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        _insert(cursor, text)
        self.moveCursor(QTextCursor.MoveOperation.Start)
        if not undoable:
            self.document().clearUndoRedoStacks()
            self.source()

    def createMimeDataFromSelection(self) -> QMimeData:  # noqa: N802 - Qt
        """Copy literal blanks so the text also works outside the editor."""
        result = super().createMimeDataFromSelection()
        cursor = self.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n")
        raw, _ = self._expand(selected, self.document().findBlock(cursor.selectionStart()).blockNumber())
        # Let Qt populate its lazy clipboard data before replacing converted spaces or markers.
        if result.text() != raw:
            result.clear()
            result.setText(raw)
        return result

    def insertFromMimeData(self, source: QMimeData) -> None:  # noqa: N802 - Qt
        """Give large pastes the same display as an opened file."""
        text = source.text()
        if not self.isReadOnly() and len(text) >= _FOLD_AT:
            cursor = self.textCursor()
            _insert(cursor, text.replace("\r\n", "\n").replace("\r", "\n"))
            self.setTextCursor(cursor)
        else:
            super().insertFromMimeData(source)
