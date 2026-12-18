"""A translated header menu with stable-key, validated column visibility settings."""

from __future__ import annotations

import json
from collections.abc import Callable

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtWidgets import QMenu, QTreeView

from je_file_tree.gui.i18n import tr
from je_file_tree.gui.navigation_profile import MODE_KEY, MODES
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import (
    ACCESSED, ACCOUNTED_ALLOCATED, ACCOUNTED_SIZE, ADVICE, COLUMN_KEYS, CREATED, DRIVE_SHARE, NAME, NEWEST, SHARE, SIZE,
)

_SETTING = "tree_visible_columns"
_DEFAULT = [key for column, key in enumerate(COLUMN_KEYS)
            if column not in (DRIVE_SHARE, ACCESSED, CREATED, ACCOUNTED_SIZE, ACCOUNTED_ALLOCATED, NEWEST)]


_PRESETS = {
    "standard": _DEFAULT,
    "simple": [COLUMN_KEYS[i] for i in (NAME, SIZE, SHARE, ADVICE)],
    "advanced": list(COLUMN_KEYS),
}


class TreeColumns:
    """Remember visible optional columns; the name always remains available for navigation."""

    def __init__(self, tree: QTreeView, settings: QSettings | None = None) -> None:
        self.tree, self.settings = tree, settings
        self.views: list[QTreeView] = [tree]  # every view of the tree's model that shows these columns
        self.listeners: list[Callable[[], object]] = []  # told after the visible columns change
        self._mode = "standard"
        self.apply_mode(settings.value(MODE_KEY, "standard") if settings is not None else "standard")
        self._offer_menu(tree)

    @property
    def _key(self) -> str:
        return _SETTING if self._mode == "standard" else f"{_SETTING}_{self._mode}"

    def apply_mode(self, mode: str) -> None:
        """Keep optional technical columns independent across presentation modes."""
        self._mode = mode if mode in MODES else "standard"
        visible = _PRESETS[self._mode]
        if self.settings is not None:
            try:
                stored = json.loads(str(self.settings.value(self._key, "null")))
            except (ValueError, RecursionError):
                stored = None  # Invalid local preferences use the default layout.
            if isinstance(stored, list) and all(isinstance(key, str) and key in COLUMN_KEYS for key in stored):
                visible = stored
        self._apply(visible)

    def add_view(self, view: QTreeView) -> None:
        """Show the same columns in ``view`` (another view of the same model) and offer the same chooser."""
        self.views.append(view)
        for column in range(len(COLUMN_KEYS)):
            view.setColumnHidden(column, self.tree.isColumnHidden(column))
        self._offer_menu(view)

    def _offer_menu(self, view: QTreeView) -> None:
        header = view.header()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(lambda point, shown=view: self.show_menu(point, shown))

    def menu(self) -> QMenu:
        """Build current translated choices, including a reset to the default columns."""
        menu = QMenu(self.tree)
        for column, key in enumerate(COLUMN_KEYS):
            action = menu.addAction(tr(key))
            action.setCheckable(True)
            action.setChecked(not self.tree.isColumnHidden(column))
            action.setEnabled(column != NAME)
            action.toggled.connect(lambda checked, number=column: self.set_visible(number, checked))
        menu.addSeparator()
        menu.addAction(tr("columns_reset"), self.reset)
        return menu

    def show_menu(self, point: QPoint, view: QTreeView | None = None) -> None:
        """Open the chooser at the requested position of ``view``'s header (the tree's by default)."""
        menu = self.menu()
        menu.exec((view or self.tree).header().mapToGlobal(point))
        menu.deleteLater()

    def set_visible(self, column: int, visible: bool) -> None:
        """Change one optional column and persist its stable translation key."""
        if 0 < column < len(COLUMN_KEYS):
            for view in self.views:
                view.setColumnHidden(column, not visible)
            self._save()
            self._changed()

    def reset(self) -> None:
        """Restore the default columns and a readable name width."""
        self._apply(_PRESETS[self._mode])
        for view in self.views:
            view.setColumnWidth(NAME, text_scaled(250))
            header = view.header()
            for column in range(header.count()):
                header.moveSection(header.visualIndex(column), column)
            header.moveSection(header.visualIndex(ADVICE), 2)
        self._save()

    def _apply(self, visible: list[str]) -> None:
        for column, key in enumerate(COLUMN_KEYS):
            for view in self.views:
                view.setColumnHidden(column, column != NAME and key not in visible)
        self._changed()

    def _changed(self) -> None:
        for listener in getattr(self, "listeners", ()):
            listener()

    def _save(self) -> None:
        if self.settings is not None:
            self.settings.setValue(self._key, json.dumps(
                [key for column, key in enumerate(COLUMN_KEYS) if not self.tree.isColumnHidden(column)]))
