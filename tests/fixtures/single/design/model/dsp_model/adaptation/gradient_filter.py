"""First-order gradient smoother."""
from ..arithmetic.fixed import round_shift


def filter_gradient(previous, gradient, shift):
    """Advance all IIR states using round-to-nearest-even."""
    return [old + round_shift(new - old, shift) for old, new in zip(previous, gradient)]
