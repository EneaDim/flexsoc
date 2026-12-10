"""Programmable real FIR using the previous coefficient bank."""
from ..arithmetic.fixed import round_shift, saturate


def fir_sample(sample, delay, taps, config):
    """Shift history, accumulate, quantize and report output clipping."""
    history = [sample, *delay[:-1]]
    accumulator = sum(tap * x for tap, x in zip(taps, history))
    raw = round_shift(accumulator, config.tap_frac)
    result = saturate(raw, config.sample_width)
    return result, history, int(result != raw)
