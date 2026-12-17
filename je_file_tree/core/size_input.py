"""Exact binary sizes shared by console reports and the search dialog."""

from decimal import Decimal, InvalidOperation

INPUT_LIMIT = 128
MAX_BYTES = (1 << 63) - 1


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
