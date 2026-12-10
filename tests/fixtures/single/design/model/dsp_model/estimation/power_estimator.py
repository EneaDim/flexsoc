"""First-order input-power estimator, in squared sample units."""
from ..arithmetic.fixed import round_shift


def estimate_power(sample, previous, shift):
    """Advance the power estimate once per accepted sample."""
    return previous + round_shift(sample * sample - previous, shift)
