"""External TX ready/valid crosses both asynchronous FIFOs."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..timing import TimingConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Verify loopback across the two asynchronous FIFO boundaries."""
    cfg = TimingConfig()
    factor = 2
    samples = tuple((k * 333 - 5000, 6000 - k * 517) for k in range(32))
    model, vectors, expected = predict(samples, cfg, factor)

    async def sequence(ctx):
        """Verify every output transfer and the two local CSR snapshots."""
        await ctx.send('tx_loopback_in')
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(samples), True)

    return Scenario(
        'tx_loopback', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, True), inputs={'tx_loopback_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
