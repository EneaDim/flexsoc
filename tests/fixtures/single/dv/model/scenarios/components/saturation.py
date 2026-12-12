"""FIR clipping and adaptation freeze."""
from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
from dsp_model.adaptation.coefficient_update import update_coefficients

SCENARIO = "saturation"


def verify():
    """Check signed endpoint saturation and absence of coefficient updates."""
    config = EqualizerConfig(adapt=False)
    initial_taps = (131071,) * 8
    model = FixedAdaptiveEqualizer(config, initial_taps)

    # The positive full-scale sample clips. The next output includes both
    # the new negative sample and the previous positive sample in the FIR delay.
    assert model.compute(32767) == 32767
    assert model.compute(-32768) == -2

    # With cleared history, the negative full-scale sample clips independently.
    model.reset()
    assert model.compute(-32768) == -32768
    assert model.clips == 1 and model.updates == 0
    assert model.taps == list(initial_taps)

    # Independently exercise both signed coefficient saturation boundaries.
    assert update_coefficients([131071, -131072], [1 << 17, -(1 << 17)],
                               EqualizerConfig(taps=2)) == ([131071, -131072], 2)
