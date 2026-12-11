"""The start page shows drives and common places as icon cards, and recent folders as tiles."""

from PySide6.QtCore import QStandardPaths

from test_gui import _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.gui import i18n, welcome
from je_file_tree.gui.icon_tile import IconTile
from je_file_tree.gui.welcome import Badge, DriveSnapshot, common_places


def test_common_places_name_each_folder_once_without_reading_it(monkeypatch):
    owned = {QStandardPaths.StandardLocation.HomeLocation: "/owned/home",
             QStandardPaths.StandardLocation.DesktopLocation: "/owned/home/Desktop",
             QStandardPaths.StandardLocation.MusicLocation: "/owned/home"}  # unset: the system says home
    monkeypatch.setattr(welcome.QStandardPaths, "writableLocation", lambda location: owned.get(location, ""))
    places = common_places()
    assert [(key, path) for key, path, _icon, _tint in places] == [("place_home", "/owned/home"),
                                                                   ("place_desktop", "/owned/home/Desktop")]


def test_place_and_recent_tiles_ask_for_a_scan(window, qapp, monkeypatch):
    monkeypatch.setattr(welcome, "drives", lambda: [])
    page = window.welcome
    _wait(qapp, lambda: not page._drive_timer.isActive() and page._drive_worker is None)
    page._place_paths = [("place_pictures", "/owned/Pictures", "image", "#3fa34d")]
    page.set_recent(["/owned/R&D/report"])
    page.retranslate()
    place = page._places.itemAt(0).widget()
    recent = page._recent_box.itemAt(0).widget()
    assert isinstance(place, IconTile) and place.title == i18n.tr("place_pictures")
    assert isinstance(recent, IconTile) and recent.title == "report" and "R&&D" in recent.text()
    requested = []
    page.scan_requested.disconnect()  # the window would start a real scan; record the request only
    page.scan_requested.connect(requested.append)
    place.click()
    recent.click()
    assert requested == ["/owned/Pictures", "/owned/R&D/report"]
    window.show()
    assert not place.grab().isNull()  # paints its badge, title and caption


def test_drive_cards_carry_a_drive_badge(window, qapp, monkeypatch):
    monkeypatch.setattr(welcome, "drives", lambda: [])
    page = window.welcome
    _wait(qapp, lambda: not page._drive_timer.isActive() and page._drive_worker is None)
    page.drive_rows = (DriveSnapshot("Q:/filetree-owned/", "Data", 1000, 400),)
    page.retranslate()
    card = page.drive_cards[0]
    assert isinstance(card.badge, Badge) and card.badge.icon_name == "drive"
