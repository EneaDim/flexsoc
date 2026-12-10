"""Constant modulus error criterion and instantaneous gradient only."""
from ..arithmetic.fixed import round_shift


def cma_error(result, target_power, sample_frac):
    """Return y(R-y^2) in the sample's fixed-point format."""
    return round_shift(result * (target_power - result * result), 2 * sample_frac)


def cma_gradient(error, delay):
    """Return one instantaneous gradient per delayed input sample."""
    return [error * sample for sample in delay]
