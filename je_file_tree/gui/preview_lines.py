"""Navigate the matching lines of an already bounded, read-only plain text preview."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QTextEdit, QToolButton, QWidget

from je_file_tree.core.formatting import format_count
from je_file_tree.core.preview import normalize_breaks
from je_file_tree.gui.i18n import tr


@dataclass(frozen=True, slots=True)
class PreviewQuery:
    """Metadata from the completed search, independent of the optional file read."""

    text: str = ""
    encoding: str = "utf-8"
    first_line: int | None = None


def _positions(text: str, query: str) -> list[tuple[int, int]]:
    """First match per line, in Qt UTF-16 units. One character can fold to several letters."""
    if not query:
        return []
    folded = text.casefold()
    term = normalize_breaks(query).casefold()
    found = []
    offset = 0
    while (start := folded.find(term, offset)) != -1:
        found.append((start, start + len(term)))
        newline = folded.find("\n", start)
        if newline == -1:
            break
        offset = newline + 1
    if not found or len(folded) == len(text) == len(text.encode("utf-16le")) // 2:
        return found
    # Only map the endpoints we use. A partial match in ß or a ligature selects the whole glyph.
    needed = {index for start, end in found for index in (start, end - 1)}
    positions: dict[int, tuple[int, int]] = {}
    offset = units = 0
    for char in text:
        following = units + (2 if ord(char) > 0xFFFF else 1)  # noqa: PLR2004 - supplementary characters
        for _ in char.casefold():
            if offset in needed:
                positions[offset] = units, following
            offset += 1
        units = following
        if len(positions) == len(needed):
            break
    return [(positions[start][0], positions[end - 1][1]) for start, end in found]


class PreviewLines(QWidget):
    """One highlight at a time, only in the displayed portion. No file access or search history."""

    def __init__(self, editor: QPlainTextEdit) -> None:
        super().__init__()
        self.editor = editor
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.previous, self.next = QToolButton(), QToolButton()
        self.previous.setArrowType(Qt.ArrowType.UpArrow)
        self.next.setArrowType(Qt.ArrowType.DownArrow)
        self.previous.hide()
        self.next.hide()
        self.previous.clicked.connect(lambda: self._go(-1))
        self.next.clicked.connect(lambda: self._go(1))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.previous)
        layout.addWidget(self.next)
        self._body = self._term = ""
        self._first_line: int | None = None
        self._start_line = 1
        self._index = self._line = 0
        self._positions: list[tuple[int, int]] = []
        self.editor.viewport().installEventFilter(self)
        self.hide()
        self.retranslate()

    @property
    def shows_first_hit(self) -> bool:
        """Whether the first visible occurrence is on the line found by the file search."""
        if not self._positions:
            return False
        block = self.editor.document().findBlock(self._positions[0][0])
        return block.blockNumber() + self._start_line == self._first_line

    def display(self, body: str, term: str, *, first_line: int | None = None, start_line: int = 1) -> None:
        """Show the search result even if previewing is disabled or its first hit is too far down."""
        self._first_line = first_line
        self.setVisible(bool(term) or first_line is not None)
        if self._body == body and self._term == term and self._start_line == start_line:
            self._describe()
            return
        if body != self._body:
            self.editor.setPlainText(body)
        self._body, self._term, self._start_line = body, term, start_line
        self._positions = _positions(body, term)
        self._index = self._line = 0
        self.previous.setVisible(len(self._positions) > 1)
        self.next.setVisible(len(self._positions) > 1)
        self.editor.setExtraSelections([])
        if self._positions:
            self._go(0)
        else:
            self._describe()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt
        if self._positions and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            # A resize can change the scroll range after Qt exposed the cursor.
            QTimer.singleShot(0, self, self._reveal)
        return super().eventFilter(obj, event)

    def _reveal(self) -> None:
        if not self._positions:
            return
        cursor = self.editor.textCursor()
        start, end = self._positions[self._index]
        if cursor.hasSelection() or cursor.position() != start:
            return
        self.editor.ensureCursorVisible()
        # Leave room for the full highlight when a long line scrolls horizontally.
        left = self.editor.cursorRect(cursor).left()
        cursor.setPosition(end)
        right = self.editor.cursorRect(cursor).right()
        width = self.editor.viewport().width()
        if right >= width and left > 0:
            bar = self.editor.horizontalScrollBar()
            bar.setValue(bar.value() + min(left, right - width + self.editor.fontMetrics().averageCharWidth()))

    def _go(self, delta: int) -> None:
        if not self._positions:
            return
        self._index = (self._index + delta) % len(self._positions)
        start, end = self._positions[self._index]
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(start)
        self._line = self._start_line + cursor.blockNumber()
        self.editor.setTextCursor(cursor)
        self._reveal()
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        mark = QTextEdit.ExtraSelection()
        mark.cursor = cursor
        mark.format.setBackground(self.editor.palette().highlight())
        mark.format.setForeground(self.editor.palette().highlightedText())
        self.editor.setExtraSelections([mark])
        self._describe()

    def _describe(self) -> None:
        if self._positions:
            self.label.setText(tr("preview_match", line=format_count(self._line),
                                  index=format_count(self._index + 1), total=format_count(len(self._positions))))
        elif self._first_line is not None:
            self.label.setText(tr("preview_first_line", line=format_count(self._first_line)))
        else:
            self.label.setText(tr("preview_no_match") if self._term else "")

    def retranslate(self) -> None:
        """Refresh localized text without rereading the document."""
        for button, key in ((self.previous, "preview_prev_match"), (self.next, "preview_next_match")):
            button.setAccessibleName(tr(key))
            button.setToolTip(tr(key))
        self._describe()
