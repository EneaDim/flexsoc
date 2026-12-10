"""Hold the first result and confirm no duplicate or lost transfer."""
from ..common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("backpressure", (12000,-10000,15000,0), seed=seed, stall=True)
