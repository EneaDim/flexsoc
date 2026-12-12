"""Hold the first result and confirm no duplicate or lost transfer."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Stall the first output before allowing the remaining transfers."""
    cfg = EqualizerConfig()
    samples = (12000, -10000, 15000, 0)
    reference, inputs, expected = predict(samples, cfg)

    async def sequence(ctx):
        """Check every output transfer and the final coherent CSR snapshot."""
        # Stall an already valid result for five cycles, then release it.
        await ctx.set_backpressure('samples_out', False)
        await ctx.send('samples_in', inputs[:1])
        await ctx.wait_event('clk_i', 'result_valid_o')
        await ctx.hold('samples_out', 5)
        await ctx.set_backpressure('samples_out', True)
        await ctx.send('samples_in', inputs[1:])
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, reference, expected[-1]['result'])

    return Scenario(
        'backpressure', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
