"""Low-energy stream freezes gradient and tap updates."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Send a low-energy stream and check the resulting filter state."""
    cfg = EqualizerConfig()
    samples = (16, -16, 0, 32, -32) * 4
    reference, inputs, expected = predict(samples, cfg)

    async def sequence(ctx):
        """Check every output transfer and the final coherent CSR snapshot."""
        # Send the complete input stream through the real handshake.
        await ctx.send('samples_in')
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, reference, expected[-1]['result'])

    return Scenario(
        'low_signal', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
