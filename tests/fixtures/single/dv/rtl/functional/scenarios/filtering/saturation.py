"""Both saturation rails with frozen coefficient gain."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Exercise both signed saturation rails using a fixed high-gain tap."""
    cfg = EqualizerConfig(adapt=False)
    taps = (131071, 0, 0, 0, 0, 0, 0, 0)
    samples = (32767, -32768, 32767, -32768)
    reference, inputs, expected = predict(samples, cfg, taps)

    async def sequence(ctx):
        """Check every output transfer and the final coherent CSR snapshot."""
        # Send the complete input stream through the real handshake.
        await ctx.send('samples_in')
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, reference, expected[-1]['result'])

    return Scenario(
        'saturation', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
