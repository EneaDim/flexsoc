"""Coefficient quantization, update and saturation."""
from ..arithmetic.fixed import round_shift, saturate


def update_coefficients(taps, gradient, config):
    """Compute the next bank without mutating the old bank; count clips."""
    shift = 2 * config.sample_frac - config.tap_frac + config.step_shift
    candidates = [tap + round_shift(value, shift) for tap, value in zip(taps, gradient)]
    updated = [saturate(value, config.tap_width) for value in candidates]
    return updated, sum(a != b for a, b in zip(candidates, updated))
