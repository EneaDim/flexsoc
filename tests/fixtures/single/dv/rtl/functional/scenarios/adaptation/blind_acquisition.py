"""Apply the same independent channel class used in L1."""
from ..common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    import numpy as np
    symbols = np.random.default_rng(seed).choice([-.5,.5], 16384)
    samples = np.rint(np.convolve(symbols,[1,.35,-.15])[:len(symbols)]*32768).astype(int)
    return build_case("blind_acquisition", samples, seed=seed)
