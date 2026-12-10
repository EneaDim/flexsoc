"""ADC input through both gearbox and timing core."""
from .common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("smoke", [(k*1000-5000, 4000-k*800) for k in range(12)], seed=seed)
