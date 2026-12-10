"""Complex Gardner timing error detector."""


def gardner_error(previous, current, midpoint):
    """Compute the signed I/Q error in squared sample units."""
    return sum((a - b) * mid for a, b, mid in zip(previous, current, midpoint))
