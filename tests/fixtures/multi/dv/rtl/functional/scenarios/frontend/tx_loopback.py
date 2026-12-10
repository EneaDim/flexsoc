"""External TX ready/valid crosses both asynchronous FIFOs."""
from ..common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("tx_loopback", [(k*333-5000, 6000-k*517) for k in range(32)], loopback=True, seed=seed)
