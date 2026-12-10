"""Independent complex interpolation known-answer vectors."""
from demo_model import TimingConfig, interpolate

SCENARIO = "interpolation"


def verify():
    """Check shared fraction and signed rounding on both channels."""
    c=TimingConfig()
    assert interpolate((-100,200),(100,-200),1<<19,c)==(0,0)
    assert interpolate((-100,200),(100,-200),1<<18,c)==(-50,100)
    assert interpolate((-32768,32767),(32767,-32768),0,c)==(-32768,32767)
