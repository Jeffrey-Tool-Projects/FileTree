"""Exact binary sizes shared by console reports and the search dialog."""

from decimal import Decimal, InvalidOperation

INPUT_LIMIT = 128
MAX_BYTES = (1 << 63) - 1
_UNITS = {"": 1, "b": 1, "k": 1 << 10, "m": 1 << 20, "g": 1 << 30, "t": 1 << 40}


def binary_size(text: str) -> int:
    """Parse a whole byte count with an optional binary suffix, such as 200M, 200MB or 200MiB."""
    number, unit = text.strip().lower(), ""
    if number.endswith(("kib", "mib", "gib", "tib")):
        number = number[:-2]
    elif number.endswith(("kb", "mb", "gb", "tb")):
        number = number[:-1]
    if number[-1:].isalpha():
        number, unit = number[:-1], number[-1]
    if unit not in _UNITS:
        raise ValueError("Invalid size unit")
    return parse_bytes(number, _UNITS[unit])


def parse_bytes(text: str, multiplier: int) -> int:
    """Convert a bounded decimal to whole bytes without decimal-context rounding."""
    try:
        if len(text) > INPUT_LIMIT:
            raise ValueError
        value = Decimal(text.strip())
        if not value.is_finite() or value < 0 or value > MAX_BYTES:
            raise ValueError
        if abs(value.as_tuple().exponent) > INPUT_LIMIT:
            raise ValueError
        numerator, denominator = value.as_integer_ratio()
        numerator *= multiplier
        result, remainder = divmod(numerator, denominator)
        if remainder or result > MAX_BYTES:
            raise ValueError
        return result
    except (InvalidOperation, ValueError, OverflowError) as error:
        raise ValueError("Invalid byte count") from error
