"""Removal-advice markers never rest on colour alone, and follow the colour-blind palette."""

from PySide6.QtGui import QColor

from je_file_tree.core.advice import LOW, MANAGED, PENDING, PERSONAL, PROTECTED, REVIEW
from je_file_tree.gui import advice_text
from je_file_tree.gui.chart_palette import COLOUR_BLIND, STANDARD, palette_controller

KINDS = (LOW, REVIEW, PERSONAL, PROTECTED, MANAGED, PENDING)


def _mask(kind):
    image = advice_text.dot(kind).pixmap(32, 32).toImage()
    return tuple(image.pixelColor(x, y).alpha() > 128 for y in range(image.height()) for x in range(image.width()))


def test_every_answer_has_its_own_shape(qapp):
    assert len(set(advice_text.SHAPES[kind] for kind in KINDS)) == len(KINDS)
    masks = [_mask(kind) for kind in KINDS]
    assert len(set(masks)) == len(KINDS), "two answers look alike without their colour"


def test_the_colour_blind_palette_swaps_the_red_green_pair(qapp):
    controller = palette_controller()
    try:
        controller.apply(COLOUR_BLIND)
        low, protected = QColor(advice_text.colour(LOW)), QColor(advice_text.colour(PROTECTED))
        assert advice_text.colour(LOW) == advice_text.ADVICE_PALETTES[COLOUR_BLIND][LOW]
        assert low.hue() > 180 and protected.hue() < 40  # blue against vermilion, not green against red
        assert advice_text.legend()[0][0] == advice_text.colour(LOW)
    finally:
        controller.apply(STANDARD)
    assert advice_text.colour(LOW) == advice_text.ADVICE_PALETTES[STANDARD][LOW]
