"""Nonzero fractional phase and asymmetric I/Q values."""
from ..common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("interpolation", [(k*2000-8000, 6000-k*1000) for k in range(12)], cfg=TimingConfig(initial_phase=1<<19,enable=False), seed=seed)
