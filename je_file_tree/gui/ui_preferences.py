"""Remember geometry and table presentation without storing file names or row data."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QEvent, QObject, QSettings, QSortFilterProxyModel, Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QApplication, QDialog, QHeaderView, QMenu, QTableView, QTreeView

from je_file_tree.gui.layout_profiles import DENSITIES as _DENSITIES
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import fit_rows, set_density, text_scale

_GEOMETRY_LIMIT = 1024
_MIN_WIDTH, _MAX_WIDTH = 16, 4000



class DensityMenu(QMenu):
    """Choose spacing independently of the global text zoom."""

    def __init__(self, menu: QMenu, settings: QSettings) -> None:
        super().__init__(menu)
        menu.addMenu(self)
        self.settings = settings
        group = QActionGroup(self)
        self.options = {}
        for mode in _DENSITIES:
            action = self.addAction("")
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, value=mode: self.apply(value))
            self.options[mode] = action
        saved = settings.value("table_density", "standard")
        self.apply(saved if saved in _DENSITIES else "standard", save=False)
        self.retranslate()

    def apply(self, mode: str, *, save: bool = True) -> None:
        """Update all existing table views, including those on inactive tabs."""
        if save:
            self.settings.setValue("table_density", mode)
        set_density(mode)
        for widget in QApplication.allWidgets():
            if isinstance(widget, QTableView):
                fit_rows(widget)
            elif isinstance(widget, DensityMenu):
                widget.options[mode].setChecked(True)

    def retranslate(self) -> None:
        """Refresh the menu in the active language."""
        self.setTitle(tr("list_density"))
        for mode, action in self.options.items():
            action.setText(tr("density_" + mode))


def _owner(widget):
    while widget is not None:
        settings = getattr(widget, "settings", None)
        if isinstance(settings, QSettings):
            return settings
        widget = widget.parentWidget()
    return None


def remember_dialog(dialog: QDialog, showing: bool) -> None:
    """Let Qt clamp restored windows to the available screen, even after a monitor is removed."""
    if not dialog.isWindow() or not type(dialog).__module__.startswith("je_file_tree.gui."):
        return
    settings = _owner(dialog)
    if settings is None:
        return
    key = "dialogs/" + type(dialog).__name__
    if showing:
        if not dialog.property("geometryLoaded"):
            dialog.setProperty("geometryLoaded", True)
            value = settings.value(key)
            if isinstance(value, QByteArray) and 0 < value.size() <= _GEOMETRY_LIMIT:
                dialog.restoreGeometry(value)
    elif not dialog.isMinimized():
        settings.setValue(key, dialog.saveGeometry())


def bind_columns(header: QHeaderView) -> None:
    """Bind only visible application headers. Never capture Qt pickers or internal list models."""
    if header.orientation() != Qt.Horizontal or header.property("columnPrefs") or not header.count():
        return
    view = header.parentWidget()
    if not isinstance(view, (QTableView, QTreeView)) or view.model() is None:
        return
    model = view.model()
    source = model.sourceModel() if isinstance(model, QSortFilterProxyModel) else model
    if not type(source).__module__.startswith("je_file_tree.gui."):
        return
    settings = _owner(view)
    if settings is not None:
        header.setProperty("columnPrefs", True)
        model_key = type(model).__name__
        if source is not model:
            model_key += "_" + type(source).__name__
        key = f"columns/{type(view.window()).__name__}/{type(view.parentWidget()).__name__}/{model_key}"
        _Columns(header, view, settings, key)


def _column_width(value):
    return str(value).isdecimal() and len(str(value)) <= len(str(_MAX_WIDTH)) and _MIN_WIDTH <= int(value) <= _MAX_WIDTH


class _Columns(QObject):
    def __init__(self, header, view, settings, key):
        super().__init__(header)
        self.header, self.view, self.settings = header, view, settings
        self.key = key + "/" + str(header.count())
        self.default_order = tuple(header.logicalIndex(i) for i in range(header.count()))
        self._restore()
        header.setSectionsMovable(True)
        header.setFirstSectionMovable(False)
        if header.contextMenuPolicy() == Qt.DefaultContextMenu:
            header.setContextMenuPolicy(Qt.CustomContextMenu)
            header.customContextMenuRequested.connect(self._choose)
        header.sectionHandleDoubleClicked.connect(self._fit)
        header.installEventFilter(self)

    def _restore(self):
        header = self.header
        for column in range(header.count()):
            value = self.settings.value(f"{self.key}/width{column}", 0)
            if (_column_width(value)
                    and header.sectionResizeMode(column) == QHeaderView.Interactive):
                header.resizeSection(column, round(int(value) * text_scale()))
            if column and self.settings.value(f"{self.key}/hidden{column}") == "yes":
                header.hideSection(column)
        columns = self.settings.value(self.key + "/order", "")
        if isinstance(columns, str) and len(columns) <= header.count() * 6:
            values = columns.split(",")
            if (len(values) == header.count() and (isinstance(self.view, QTableView) or values[0] == "0")
                    and set(values) == {str(i) for i in range(header.count())}):
                self._reorder(tuple(map(int, values)))
        order = self.settings.value(self.key + "/sort", "")
        if self.view.isSortingEnabled() and isinstance(order, str):
            col, _, direction = order.partition("/")
            if (col.isdecimal() and len(col) <= len(str(header.count())) and int(col) < header.count()
                    and direction in ("0", "1")):
                self.view.sortByColumn(int(col), Qt.SortOrder(int(direction)))

    def _reorder(self, order: tuple[int, ...]) -> None:
        for destination, logical in enumerate(order):
            start = self.header.visualIndex(logical)
            if start != destination and start >= 0:
                self.header.moveSection(start, destination)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Save stable logical widths when the table closes or switches to cards."""
        if getattr(self, "settings", None) is None:
            # The header hides while it is destroyed, after the wrapper of this child filter lost its
            # state (seen on Linux in CI teardown): there is no table left to remember.
            return False
        if event.type() == QEvent.Hide and watched.count():
            for col in range(watched.count()):
                if not watched.isSectionHidden(col) and watched.sectionResizeMode(col) == QHeaderView.Interactive:
                    self.settings.setValue(f"{self.key}/width{col}", round(watched.sectionSize(col) / text_scale()))
            columns = ",".join(str(watched.logicalIndex(i)) for i in range(watched.count()))
            self.settings.setValue(self.key + "/order", columns)
            if self.view.isSortingEnabled():
                sort = f"{watched.sortIndicatorSection()}/{watched.sortIndicatorOrder().value}"
                self.settings.setValue(self.key + "/sort", sort)
        return False

    def _fit(self, column):
        if self.header.sectionResizeMode(column) == QHeaderView.Interactive:
            self.view.resizeColumnToContents(column)

    def _choose(self, position):
        menu = QMenu(self.header)
        for col in range(1, self.header.count()):
            title = self.header.model().headerData(col, Qt.Horizontal, Qt.DisplayRole)
            if not title:
                continue
            action = menu.addAction(str(title))
            action.setCheckable(True)
            action.setChecked(not self.header.isSectionHidden(col))
            action.triggered.connect(lambda checked, index=col: self._toggle(index, checked))
        menu.addSeparator()
        menu.addAction(tr("interface_order"), lambda: self._reorder(self.default_order))
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.popup(self.header.mapToGlobal(position))

    def _toggle(self, col, visible):
        self.header.setSectionHidden(col, not visible)
        self.settings.setValue(f"{self.key}/hidden{col}", "no" if visible else "yes")
