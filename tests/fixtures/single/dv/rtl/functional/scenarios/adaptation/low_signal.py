"""Low-energy stream freezes gradient and tap updates."""
from ..common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("low_signal", (16,-16,0,32,-32)*4, seed=seed)
