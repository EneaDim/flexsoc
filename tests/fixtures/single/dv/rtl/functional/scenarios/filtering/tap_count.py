"""Use a smaller elaborated tap count and a distinct committed configuration."""
from ..common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("tap_count", (18000,0,-18000,0,1000), cfg=EqualizerConfig(taps=4,step_shift=4), initial=(65536,0,0,0), seed=seed)
