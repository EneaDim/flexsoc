"""Exercise a non-default rational clock relationship."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Send unique TX samples across independent clock domains."""
    cfg = TimingConfig()
    factor = 1
    samples = tuple((k * 233 - 5000, 6000 - k * 317) for k in range(48))
    model, vectors, expected = predict(samples, cfg, factor)

    async def sequence(ctx):
        """Verify every output transfer and the two local CSR snapshots."""
        await ctx.send('tx_loopback_in')
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(samples), True)

    return Scenario(
        'async_clocks', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, True), inputs={'tx_loopback_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        clock_periods={'clk_tx_i': 6000, 'clk_adc_i': 14000, 'clk_dsp_i': 5000},  # ps
        timeout_us=max(1000, len(samples)),
    )
