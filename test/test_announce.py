"""Results are read aloud by screen readers; progress text is not."""

from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QLabel

from je_file_tree.gui import announce as announce_module, window_scans
from je_file_tree.gui.i18n import tr

from test_gui import _scanned, window as window  # noqa: PLC0414 - shared fixture


def test_an_announcement_reaches_assistive_technology_only_when_one_listens(qapp, monkeypatch):
    sent = []
    monkeypatch.setattr(QAccessible, "updateAccessibility", lambda event: sent.append(
        (event.message(), event.politeness())))
    label = QLabel()
    try:
        monkeypatch.setattr(QAccessible, "isActive", lambda: False)
        assert not announce_module.announce(label, "quiet") and sent == []
        monkeypatch.setattr(QAccessible, "isActive", lambda: True)
        assert announce_module.announce(label, "done")
        assert announce_module.announce(label, "failed", urgent=True)
        assert not announce_module.announce(label, ""), "nothing to say"
    finally:
        label.deleteLater()
    assert sent == [("done", QAccessible.AnnouncementPoliteness.Polite),
                    ("failed", QAccessible.AnnouncementPoliteness.Assertive)]


def test_a_finished_scan_is_announced(window, qapp, sample_tree, monkeypatch):
    said = []
    monkeypatch.setattr(window_scans, "announce", lambda _widget, text, urgent=False: said.append((text, urgent)))
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    assert said and said[0][1] is False
    assert said[0][0].startswith(tr("announce_scan_done", name=root.name, size="", files="").split(":")[0])
