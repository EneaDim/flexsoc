"""Apply the same independent channel class used in L1."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Exercise acquisition with a reproducible distorted symbol stream."""
    import numpy as np

    cfg = EqualizerConfig()
    # Apply the authored three-tap channel before quantizing to signed Q15.
    symbols = np.random.default_rng(seed).choice([-.5, .5], 16384)
    samples = np.rint(np.convolve(symbols, [1, .35, -.15])[:len(symbols)] * 32768).astype(int)
    reference, inputs, expected = predict(samples, cfg)

    async def sequence(ctx):
        """Check every output transfer and the final coherent CSR snapshot."""
        # Send the complete input stream through the real handshake.
        await ctx.send('samples_in')
        await ctx.wait_checked('samples_out')
        await check_snapshot(ctx, reference, expected[-1]['result'])

    return Scenario(
        'blind_acquisition', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
