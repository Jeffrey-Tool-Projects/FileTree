"""Prepare common per-folder limits without changing an existing draft or unselected paths."""

from __future__ import annotations

from collections.abc import Generator

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from je_file_tree.core.compare import folder_key
from je_file_tree.core.formatting import format_count
from je_file_tree.core.growth import GrowthRule
from je_file_tree.core.growth_input import MAX_LIMIT_BYTES
from je_file_tree.core.node import PACE_EVERY
from je_file_tree.core.size_input import binary_size
from je_file_tree.gui.change_filters import field_label
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.tables import display_path
from je_file_tree.gui.window_fit import fit_window


def insertable(path: str) -> bool:
    """A recorded file name must round-trip through one line without adding or changing a rule."""
    if (not path or path.startswith("\ufeff") or path.splitlines() != [path]
            or display_path(path) != path or "\xa0" in path):
        return False
    try:
        return GrowthRule(path, 0).path == path
    except ValueError:
        return False


def _wrapped(message: str = "") -> QLabel:
    label = QLabel(message)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class BatchLimitsDialog(QDialog):
    """Apply one threshold to the selected paths that are representable and have no rule yet."""

    def __init__(self, paths: tuple[str, ...], rules: tuple[GrowthRule, ...], text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("growth_batch").removesuffix("…"))
        self.additions: list[str] = []
        self._bytes = len(text.encode("utf-8")) + int(bool(text) and not text.endswith("\n"))
        self._steps = self._prepare(paths, rules)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.setSingleShot(True)
        self._ready = False
        self.summary = _wrapped(tr("changes_running"))
        self.amount = QLineEdit()
        self.amount.setPlaceholderText("200MiB")
        self.amount.textChanged.connect(self._validate)
        self.feedback = _wrapped()
        self.feedback.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.add = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.add.setText(tr("growth_add_draft"))
        self.add.setDefault(True)
        self.add.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("date_cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(field_label("growth_each", self.amount))
        layout.addWidget(self.amount)
        layout.addWidget(self.feedback, 1)
        layout.addWidget(buttons)
        self.amount.setFocus()
        self._advance()
        fit_window(self, 480, 215)

    def _prepare(self, paths: tuple[str, ...], rules: tuple[GrowthRule, ...]) -> Generator[None, None, None]:
        seen = set()
        for i, rule in enumerate(rules, 1):
            seen.add(folder_key(rule.path))
            if i % PACE_EVERY == 0:
                yield
        kept = skipped = 0
        for i, path in enumerate(paths, 1):
            if not insertable(path):
                skipped += 1
            elif (key := folder_key(path)) in seen:
                kept += 1
            else:
                seen.add(key)
                self._bytes += len(path.encode("utf-8")) + 1 + int(bool(self.additions))
                self.additions.append(path)
            if i % PACE_EVERY == 0:
                yield
        self.summary.setText(tr("growth_batch_count", count=format_count(len(self.additions)),
                                kept=format_count(kept), skipped=format_count(skipped)))

    def _advance(self) -> None:
        # Yield between groups so a large selection can be cancelled without touching the draft.
        try:
            next(self._steps)
        except StopIteration:
            self._ready = True
            self.amount.setEnabled(bool(self.additions))
            self._validate()
        else:
            self._timer.start(0)

    def _validate(self) -> None:
        size = self.amount.text().strip()
        error = ""
        if size:
            try:
                if size.splitlines() != [size]:
                    raise ValueError
                binary_size(size)
            except ValueError:
                error = tr("growth_bad_size")
            else:
                if self._bytes + len(size.encode("utf-8")) * len(self.additions) > MAX_LIMIT_BYTES:
                    error = tr("growth_batch_large")
        tip = tr("growth_batch_hint") if self.additions else ""
        self.feedback.setText(error or tip)
        self.amount.setAccessibleDescription(self.summary.text() + " " + self.feedback.text())
        self.add.setEnabled(self._ready and bool(self.additions) and bool(size) and not error)

    def lines(self) -> str:
        """Return only the new rules, in the order shown by the comparison."""
        size = self.amount.text().strip()
        return "\n".join(f"{path}={size}" for path in self.additions)

    def done(self, result: int) -> None:
        """Do not accept a pending or invalid group even when Enter is pressed."""
        if result == self.DialogCode.Accepted and not self.add.isEnabled():
            return
        self._timer.stop()
        self._steps.close()
        super().done(result)
