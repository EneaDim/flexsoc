"""TX can stop under output backpressure without losing samples."""
from ..common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("backpressure", [(k*333-5000,6000-k*517) for k in range(32)], loopback=True, stall=True, seed=seed)
