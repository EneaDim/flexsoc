"""Both saturation rails with frozen coefficient gain."""
from ..common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("saturation", (32767,-32768,32767,-32768), cfg=EqualizerConfig(adapt=False), initial=(131071,0,0,0,0,0,0,0), seed=seed)
