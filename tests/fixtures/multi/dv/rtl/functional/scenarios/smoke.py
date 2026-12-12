"""ADC input through both gearbox and timing core."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from .timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Exercise nominal ADC-to-DSP transfers and verify final loop state."""
    cfg = TimingConfig()
    factor = 2
    samples = tuple((k * 1000 - 5000, 4000 - k * 800) for k in range(12))
    model, vectors, expected = predict(samples, cfg, factor)

    async def sequence(ctx):
        """Verify every output transfer and the two local CSR snapshots."""
        await ctx.send('adc_in')
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(samples), False)

    return Scenario(
        'smoke', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, False), inputs={'adc_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
