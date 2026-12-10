"""FIR clipping and adaptation freeze."""
from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
from dsp_model.adaptation.coefficient_update import update_coefficients

SCENARIO = "saturation"


def verify():
    """Check signed endpoint saturation and absence of coefficient updates."""
    m = FixedAdaptiveEqualizer(EqualizerConfig(adapt=False), (131071,)*8)
    assert m.compute(32767) == 32767
    assert m.compute(-32768) == -2
    m.reset()
    assert m.compute(-32768) == -32768
    assert m.clips == 1 and m.updates == 0
    assert m.taps == [131071]*8
    assert update_coefficients([131071, -131072], [1<<17, -(1<<17)],
                               EqualizerConfig(taps=2)) == ([131071, -131072], 2)
