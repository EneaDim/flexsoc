"""Closed-loop QPSK phase and frequency tracking, using independent stimulus."""
from ..common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    import numpy as np
    from ..utilities.stimulus import qpsk
    _, wave, _ = qpsk(seed,1,1000)
    samples = np.clip(np.rint(np.column_stack([wave.real,wave.imag])*32768),-32768,32767).astype(int)
    return build_case("frequency_tracking", samples[:len(samples)//2*2], seed=seed)
