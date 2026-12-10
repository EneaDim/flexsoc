"""Independent known-answer timing-recovery tests, without a simulator."""
import importlib
import sys

import pytest
from scripts.run_ip_flow import FIXTURES


@pytest.fixture
def multi_model(monkeypatch):
    """Import the actual reference package and discard its module cache."""
    monkeypatch.syspath_prepend(str(FIXTURES / "multi/design/model"))
    try:
        yield importlib.import_module("demo_model")
    finally:
        for name in tuple(sys.modules):
            if name == "demo_model" or name == "dsp_model" or name.startswith("dsp_model."):
                del sys.modules[name]


@pytest.mark.parametrize("left,right,mu,expected", [
    ((0, 0), (100, -100), 0, (0, 0)),
    ((0, 0), (100, -100), 1 << 19, (50, -50)),
    ((-32768, 32767), (32767, -32768), 1 << 19, (0, -1)),
    ((0, 0), (1, -1), 1 << 19, (0, 0)),
    ((0, 0), (3, -3), 1 << 19, (2, -2)),
])
def test_complex_interpolation(multi_model, left, right, mu, expected):
    """Check signed delta, common phase and ties-to-even."""
    assert multi_model.interpolate(left, right, mu, multi_model.TimingConfig()) == expected


def test_open_loop_spacing_and_reset(multi_model):
    """An open loop emits positions 0, 4 and 8 without cycle assumptions."""
    model = multi_model.FixedTiming(multi_model.TimingConfig(enable=False))
    samples = [(100*k, -100*k) for k in range(10)]
    assert [y for x in samples for y in model.compute(x)] == [(0, 0), (400, -400), (800, -800)]
    model.reset()
    assert model.symbols == 0 and model.compute(samples[0]) == ()
    assert model.compute(samples[1]) == ((0, 0),)
