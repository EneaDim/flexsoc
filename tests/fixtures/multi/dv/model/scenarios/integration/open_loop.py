"""Open-loop sampling is based on accepted samples, not clock cycles."""
from demo_model import TimingConfig, FixedTiming
from dsp_model.timing_recovery.control.nco import next_positions

SCENARIO = "open_loop"


def verify():
    """Check exact positions, I/Q ordering, and no output before a right sample."""
    m=FixedTiming(TimingConfig(enable=False,initial_phase=1<<19))
    actual=[]
    for n in range(19):
        actual.extend(m.compute((2*n,-4*n)))
    assert actual==[(1,-2),(9,-18),(17,-34),(25,-50),(33,-66)]
    m.reset()
    assert not m.compute((0,0))
    assert m.compute((2,-4))==((1,-2),)
    assert next_positions(0, 1, TimingConfig()) == ((4<<20)+1, 2<<20)
