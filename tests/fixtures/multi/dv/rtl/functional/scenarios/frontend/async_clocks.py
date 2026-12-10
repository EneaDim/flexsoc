"""Exercise a non-default rational clock relationship."""
from ..common import TimingConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("async_clocks", [(k*233-5000,6000-k*317) for k in range(48)], loopback=True, factor=1, seed=seed, clock_periods={"clk_tx_i": 6000, "clk_adc_i": 14000, "clk_dsp_i": 5000})
