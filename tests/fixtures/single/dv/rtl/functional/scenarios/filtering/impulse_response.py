"""Frozen asymmetric impulse tests coefficient order."""
from ..common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("impulse_response", (16384, *([0]*9)), cfg=EqualizerConfig(adapt=False), initial=(32768,-16384,8192,0,0,0,0,0), seed=seed)
