"""Unique sample codes and factor four packing."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Check lane ordering using asymmetric I/Q codes and frozen correction."""
    cfg = TimingConfig(enable=False, initial_phase=1 << 19)
    factor = 4
    samples = tuple((k * 731 - 12000, 17000 - k * 941) for k in range(32))
    model, vectors, expected = predict(samples, cfg, factor)

    async def sequence(ctx):
        """Verify every output transfer and the two local CSR snapshots."""
        await ctx.send('adc_in')
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(samples), False)

    return Scenario(
        'gearbox_order', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, False), inputs={'adc_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
