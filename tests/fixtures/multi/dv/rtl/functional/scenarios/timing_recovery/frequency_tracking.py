"""Closed-loop QPSK phase and frequency tracking, using independent stimulus."""
from dataclasses import asdict
import numpy as np

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from ..timing import TimingConfig, check_snapshot, configuration, predict
from ..utilities.stimulus import qpsk


def build(seed=1):
    """Track an independent QPSK waveform with phase and frequency impairment."""
    cfg = TimingConfig()
    factor = 2
    # Quantize the independent waveform to signed Q15 and retain complete words.
    _, wave, _ = qpsk(seed, 1, 1000)
    samples = np.clip(np.rint(np.column_stack([wave.real, wave.imag]) * 32768),
                      -32768, 32767).astype(int)
    samples = samples[:len(samples) // 2 * 2]
    model, vectors, expected = predict(samples, cfg, factor)

    async def sequence(ctx):
        """Verify every output transfer and the two local CSR snapshots."""
        await ctx.send('adc_in')
        await ctx.wait_checked('symbols_out')
        await check_snapshot(ctx, model, len(samples), False)

    return Scenario(
        'frequency_tracking', sequence, seed=seed, model_config=asdict(cfg),
        rtl_parameters={'GearboxFactor': factor, 'SamplesPerSymbol': cfg.samples_per_symbol},
        csr_config=configuration(cfg, False), inputs={'adc_in': vectors},
        expected={'symbols_out': (StreamExpectation(expected),)},
        timeout_us=max(1000, len(samples)),
    )
