"""Explicit signed fixed-point arithmetic; values are unscaled integers."""


def round_shift(value: int, shift: int) -> int:
    """Divide by 2**shift, round to nearest with ties to even, including negatives."""
    if shift < 0:
        return value << -shift
    if shift == 0:
        return value
    quotient, remainder = divmod(value, 1 << shift)
    half = 1 << (shift - 1)
    return quotient + int(remainder > half or (remainder == half and quotient & 1))


def saturate(value: int, width: int) -> int:
    """Clamp a signed integer to its specified two's-complement width."""
    return min((1 << (width - 1)) - 1, max(-(1 << (width - 1)), value))
