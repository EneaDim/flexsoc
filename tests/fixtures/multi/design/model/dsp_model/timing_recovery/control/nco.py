"""Schedule the next symbol and its midpoint on the accepted-sample time axis."""


def next_positions(target, correction, config):
    """Advance the NCO and floor the midpoint to the fixed-point grid."""
    symbol = target + (config.samples_per_symbol << config.phase_frac) + correction
    return symbol, (target + symbol) // 2
