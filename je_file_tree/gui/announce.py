"""Say a result aloud through the platform's screen reader, without moving focus (UI plan #311).

Status-bar text is not read by screen readers when it changes, so a finished scan or removal went unheard.
Only results are announced; progress text that changes many times a second is not.
"""

from __future__ import annotations

from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import QWidget


def announce(widget: QWidget, text: str, *, urgent: bool = False) -> bool:
    """Ask assistive technology to read ``text``; ``urgent`` interrupts what it is saying. False when none listens."""
    if not text or not QAccessible.isActive():
        return False
    event = QAccessibleAnnouncementEvent(widget, text)
    event.setPoliteness(QAccessible.AnnouncementPoliteness.Assertive if urgent
                        else QAccessible.AnnouncementPoliteness.Polite)
    QAccessible.updateAccessibility(event)
    return True
