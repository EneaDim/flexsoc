"""Use a smaller elaborated tap count and a distinct committed configuration."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Exercise the four-tap implementation with a different adaptation step."""
    cfg = EqualizerConfig(taps=4, step_shift=4)
    taps = (65536, 0, 0, 0)
    samples = (18000, 0, -18000, 0, 1000)
    reference, inputs, expected = predict(samples, cfg, taps)

    async def sequence(ctx):
        """Check every output transfer and the final coherent CSR snapshot."""
        # Send the complete input stream through the real handshake.
        await ctx.send('samples_in')
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, reference, expected[-1]['result'])

    return Scenario(
        'tap_count', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
