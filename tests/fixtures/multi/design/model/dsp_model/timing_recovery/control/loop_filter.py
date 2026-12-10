"""Quantized proportional-integral timing controller."""
from ...arithmetic.fixed import round_shift


def loop_step(error, integral, config):
    """Return bounded integral and spacing correction; freeze in open loop."""
    if not config.enable:
        return integral, 0
    shift = 2 * config.sample_frac - config.phase_frac
    integral = max(-config.integral_limit, min(config.integral_limit,
                   integral + round_shift(error, shift + config.ki_shift)))
    correction = integral + round_shift(error, shift + config.kp_shift)
    return integral, max(-config.step_limit, min(config.step_limit, correction))
