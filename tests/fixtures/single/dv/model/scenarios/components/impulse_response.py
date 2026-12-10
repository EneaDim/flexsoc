"""Impulse response and signed rounding against hand-computed FIR outputs."""
from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
from dsp_model.arithmetic.fixed import round_shift
from dsp_model.filtering.fir import fir_sample
from utilities.artifacts import plot, save

SCENARIO = "impulse_response"


def verify():
    """Check tap order, rounding ties, negative samples, and reset."""
    m = FixedAdaptiveEqualizer(EqualizerConfig(adapt=False), (32768, -16384, 8192, 0, 0, 0, 0, 0))
    observed = [m.compute(x) for x in (16384, 0, 0, 0)]
    assert observed == [8192, -4096, 2048, 0]
    m.reset()
    assert m.compute(-16384) == -8192
    assert [round_shift(x, 1) for x in (-5, -3, -1, 1, 3, 5)] == [-2,-2,0,0,2,2]
    # Independent FIR component and recorded impulse response.
    y, delay, clips = fir_sample(16384, [0, 0], [32768, -16384], EqualizerConfig(taps=2))
    assert (y, delay, clips) == (8192, [16384, 0], 0)
    save("impulse_response", {"rounding": "nearest ties-to-even"},
         {"sample": [0,1,2,3], "output": observed}, case=SCENARIO,
         plots=[plot("FIR impulse response", "sample", "Sample index", "Output (signed Q15 code)", ("output", "Checked response"))])
