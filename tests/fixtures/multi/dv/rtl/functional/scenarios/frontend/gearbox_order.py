"""Unique sample codes and factor four packing."""
from ..common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("gearbox_order", [(k*731-12000, 17000-k*941) for k in range(32)], cfg=TimingConfig(enable=False,initial_phase=1<<19), factor=4, seed=seed)
