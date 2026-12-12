"""Open-loop sampling is based on accepted samples, not clock cycles."""
from demo_model import TimingConfig, FixedTiming
from dsp_model.timing_recovery.control.nco import next_positions

SCENARIO = "open_loop"


def verify():
    """Check exact positions, I/Q ordering, and no output before a right sample."""
    # Disable correction and start half a Q20 sample interval from the origin.
    config = TimingConfig(enable=False, initial_phase=1 << 19)
    samples = [(2 * n, -4 * n) for n in range(19)]
    expected = [(1, -2), (9, -18), (17, -34), (25, -50), (33, -66)]
    model = FixedTiming(config)
    actual = []
    for sample in samples:
        actual.extend(model.compute(sample))
    assert actual == expected

    # Reset restores fractional phase. The interpolator must wait for the
    # second accepted sample before it can form the first symbol.
    model.reset()
    assert not model.compute((0, 0))
    assert model.compute((2, -4)) == ((1, -2),)
    assert next_positions(0, 1, TimingConfig()) == ((4 << 20) + 1, 2 << 20)
