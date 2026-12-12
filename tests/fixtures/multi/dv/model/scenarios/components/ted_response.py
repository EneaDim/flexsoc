"""Check the Gardner sign convention using a manually constructed transition."""
from demo_model import TimingConfig, FixedTiming
from dsp_model.timing_recovery.detection.gardner import gardner_error
from dsp_model.timing_recovery.control.loop_filter import loop_step
from utilities.stimulus import qpsk
from utilities.artifacts import plot, save
import numpy as np

SCENARIO = "ted_response"


def verify():
    """Positive midpoint times a negative symbol difference must yield negative error."""
    config = TimingConfig(enable=True)
    samples = [(-8192, -8192), (0, 0), (4096, 4096), (0, 0), (8192, 8192), (0, 0)]
    model = FixedTiming(config)
    for sample in samples:
        model.compute(sample)
    # Negative detector error advances the next symbol relative to nominal.
    assert model.error == -134217728
    assert model.integral < 0 and model.next_symbol < 8 * (1 << 20)

    # Verify the detector and PI update separately, including disabled tracking.
    assert gardner_error((4, -2), (-4, 2), (3, 5)) == 4
    assert loop_step(1 << 19, 0, TimingConfig()) == (1, 129)
    assert loop_step(1 << 19, 7, TimingConfig(enable=False)) == (7, 0)

    # Open-loop S-curve: independent pulse-shaped waveform and known phase offsets.
    _, samples, _ = qpsk(1, 0, 0, count=1024)
    index = np.arange(len(samples))
    positions = np.arange(8, 1000) * 4
    offsets = np.linspace(-2, 2, 41)
    errors = []
    # Sweep the offset in ADC sample intervals, not clock cycles.
    for offset in offsets:
        def at(pos):
            """Interpolate the independent waveform, then quantize I/Q."""
            return np.rint(np.column_stack([np.interp(pos, index, samples.real),
                                            np.interp(pos, index, samples.imag)])*32768).astype(int)
        previous, current, midpoint = at(positions-4+offset), at(positions+offset), at(positions-2+offset)
        errors.append(float(np.mean([gardner_error(a, b, mid)/2**30
                                     for a,b,mid in zip(previous,current,midpoint)])))
    assert errors[10] > 0 and errors[30] < 0
    save("gardner_scurve", {"characterization_only": True},
         {"offset": offsets, "mean_error": errors}, case=SCENARIO,
         configuration={"seed": 1, "rolloff": .35, "symbols_per_offset": len(positions)}, plots=[
         plot("Open-loop Gardner S-curve", "offset", "Sampling offset (ADC samples)",
              "Mean TED error (normalized amplitude²)", ("mean_error", "Measured detector"),
              limits=[{"value": 0, "label": "Zero error"}])])
