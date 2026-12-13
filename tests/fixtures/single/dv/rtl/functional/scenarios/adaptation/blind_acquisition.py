"""Apply the same independent channel class used in L1."""
from dataclasses import asdict

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from ..equalizer import EqualizerConfig, check_snapshot, configuration, predict


def build(seed=1):
    """Exercise acquisition with a reproducible distorted symbol stream."""
    # 1. Prepare test-specific configuration, stimulus and expected behavior.
    import numpy as np

    cfg = EqualizerConfig()
    # Apply the authored three-tap channel before quantizing to signed Q15.
    symbols = np.random.default_rng(seed).choice([-.5, .5], 16384)
    samples = np.rint(np.convolve(symbols, [1, .35, -.15])[:len(symbols)] * 32768).astype(int)
    reference, inputs, expected = predict(samples, cfg)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Check every output transfer and the final coherent CSR snapshot."""
        # Send the complete input stream through the real handshake.
        await tb.send('samples_in')
        await tb.wait_checked('samples_out')
        await check_snapshot(tb, reference, expected[-1]['result'])

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        'blind_acquisition', sequence, seed=seed,
        model_config=asdict(cfg),
        rtl_parameters={'NumTaps': cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, reference.initial_taps),
        inputs={'samples_in': inputs},
        expected={'samples_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples) * 2),
    )
