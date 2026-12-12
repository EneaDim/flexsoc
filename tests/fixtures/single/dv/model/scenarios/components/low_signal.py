"""Low-power gate and invalid initialization."""
import pytest
from demo_model import FixedAdaptiveEqualizer
from dsp_model.estimation.power_estimator import estimate_power
from dsp_model.adaptation.cma import cma_error, cma_gradient
from dsp_model.adaptation.gradient_filter import filter_gradient

SCENARIO = "low_signal"


def verify():
    """An idle signal must not cause blind adaptation."""
    model = FixedAdaptiveEqualizer()
    initial_taps = list(model.taps)

    # A zero-valued input stream must remain silent, with no coefficient updates.
    assert all(model.compute(0) == 0 for _ in range(100))
    assert model.taps == initial_taps and model.updates == 0

    # Reject an all-zero initial filter, which cannot bootstrap blind adaptation.
    with pytest.raises(ValueError):
        FixedAdaptiveEqualizer(initial_taps=(0,) * 8)

    # Independent known-answer checks for the estimator and adaptation arithmetic.
    assert estimate_power(8, 0, 2) == 16
    assert estimate_power(0, 16, 2) == 12
    assert cma_error(16384, 1 << 28, 15) == 0
    assert cma_error(8192, 1 << 28, 15) == 1536
    assert cma_gradient(-2, [3, -4]) == [-6, 8]
    assert filter_gradient([0, 4], [8, -4], 2) == [2, 2]
