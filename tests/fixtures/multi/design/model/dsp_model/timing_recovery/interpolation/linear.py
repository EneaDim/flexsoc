"""Linear complex interpolator."""
from ...arithmetic.fixed import round_shift, saturate


def interpolate(left, right, mu, cfg):
    """Linear interpolation at one common fractional position for I and Q."""
    if not 0 <= mu < 1 << cfg.phase_frac:
        raise ValueError("fraction outside interpolation interval")
    return tuple(saturate(a + round_shift((b-a)*mu, cfg.phase_frac), cfg.sample_width)
                 for a, b in zip(left, right))
