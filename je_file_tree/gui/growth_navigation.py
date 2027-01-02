"""Jump from a measured limit to its exact line in the editable draft."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import QMenu, QTableView

from je_file_tree.core.growth import GrowthCheck, GrowthRule
from je_file_tree.gui.growth_editor import LimitEditor
from je_file_tree.gui.i18n import tr


class RuleNavigator(QObject):
    """Select the source line for a result, or cycle through issues in input order."""

    def __init__(self, editor: LimitEditor, table: QTableView, menu: QMenu) -> None:
        super().__init__(editor)
        self._editor, self._table = editor, table
        self._rules: tuple[GrowthRule, ...] = ()
        self._checks: tuple[GrowthCheck, ...] = ()
        self._issues: tuple[int, ...] = ()
        self._error: int | None = None
        self._busy = False
        menu.addSeparator()
        self.next_issue = menu.addAction(tr("growth_next"))
        self.previous_issue = menu.addAction(tr("growth_previous"))
        for action, key, delta in ((self.next_issue, "F4", 1), (self.previous_issue, "Shift+F4", -1)):
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(lambda _checked=False, step=delta: self._step(step))
            editor.window().addAction(action)
        table.doubleClicked.connect(lambda index: self._jump(index.row(), path=index.column() == 0))
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), table)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(self._current)
        hint = tr("growth_jump_hint")
        table.setAccessibleDescription(hint)
        table.setToolTip(hint)
        editor.setToolTip(hint)

    def reset(self, rules: tuple[GrowthRule, ...] = (), checks: tuple[GrowthCheck, ...] = (),
              *, error: int | None = None) -> None:
        """Rebuild the issue index only after a preview is complete or invalidated."""
        self._rules, self._checks, self._error = rules, checks, error
        self._issues = tuple(i for i, check in enumerate(checks) if check.over_by or check.reason)
        self.busy(False)

    def busy(self, active: bool) -> None:
        """File operations freeze both the draft and the shortcuts that target it."""
        self._busy = active
        ready = not active and (bool(self._issues) or self._error is not None)
        self.next_issue.setEnabled(ready)
        self.previous_issue.setEnabled(ready)

    def _step(self, step: int) -> None:
        if self._busy:
            return
        if self._error is not None:
            self._select(self._error)
        elif self._issues:
            current = self._table.currentIndex().row()
            if step > 0:
                index = bisect_right(self._issues, current) % len(self._issues)
            else:
                index = bisect_left(self._issues, current) - 1
            self._jump(self._issues[index])

    def _current(self) -> None:
        index = self._table.currentIndex()
        self._jump(index.row(), path=index.column() == 0)

    def edit_size(self, row: int) -> None:
        """Select the existing size instead of inserting a duplicate folder rule."""
        self._jump(row, path=False)

    def _jump(self, row: int, *, path: bool | None = None) -> None:
        if self._busy or not 0 <= row < min(len(self._rules), len(self._checks)):
            return
        line = self._rules[row].line
        if line is not None:
            if path is None:
                path = bool(self._checks[row].reason)
            self._table.setCurrentIndex(self._table.model().index(row, 0 if path else 2))
            self._table.selectRow(row)
            self._select(line, path)

    def _select(self, line: int, path: bool | None = None) -> None:
        block = self._editor.source_block(line)
        if not block.isValid():
            return
        start = block.position()
        end = start + block.length() - 1
        _, separator, size = block.text().rpartition("=")
        if separator and path is not None:
            # Qt cursor positions count UTF-16 units. Calculate from the end so even long paths stay intact.
            value_start = end - len(size.encode("utf-16-le")) // 2
            if path:
                end = value_start - 1
            else:
                start = value_start
        cursor = QTextCursor(block)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self._editor.setTextCursor(cursor)
        self._editor.centerCursor()
        self._editor.setFocus()
