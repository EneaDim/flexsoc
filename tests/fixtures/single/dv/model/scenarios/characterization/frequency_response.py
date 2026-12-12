"""Compare a frozen FIR to the independent SciPy frequency response."""
import numpy as np
from scipy.signal import freqz, group_delay
from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
from utilities.artifacts import plot, save

SCENARIO = "frequency_response"


def verify():
    """Check three normalized moving-average coefficients and spectral null."""
    # Freeze adaptation; the three taps define a symmetric low-pass FIR.
    taps = (16384, 32768, 16384, 0, 0, 0, 0, 0)
    model = FixedAdaptiveEqualizer(EqualizerConfig(adapt=False), taps)
    samples = (16384, *([0] * 7))
    impulse = np.array([model.compute(x) for x in samples]) / 16384

    # Independent analytic magnitude for [1/4, 1/2, 1/4].
    w, h = freqz(impulse, worN=512, include_nyquist=True)
    expected = (1 + np.cos(w)) / 2
    assert np.max(np.abs(np.abs(h) - expected)) < 1e-12
    # Phase and group delay are undefined at the spectral null; exclude that bin.
    mask = np.abs(h) > 1e-12
    _, delay = group_delay((impulse, 1), w=w[mask])
    save("frequency_response", {"dc_gain": float(abs(h[0])), "nyquist_gain": float(abs(h[-1]))},
         {"frequency": w/np.pi, "magnitude_db": 20*np.log10(np.maximum(np.abs(h), 1e-8)),
          "reference_db": 20*np.log10(np.maximum(expected, 1e-8))}, case=SCENARIO,
         configuration={"db_floor": -160, "taps": taps}, plots=[
         plot("FIR magnitude response", "frequency", "Normalized frequency (× Nyquist)", "Magnitude (dB)",
              ("magnitude_db", "Measured impulse response"), ("reference_db", "Independent reference"))])
    save("phase_response", {}, {"frequency": w[mask]/np.pi,
         "phase": np.unwrap(np.angle(h[mask])), "group_delay": delay}, case=SCENARIO, plots=[
         plot("FIR phase response", "frequency", "Normalized frequency (× Nyquist)", "Phase (rad)", ("phase", "Phase")),
         plot("FIR group delay", "frequency", "Normalized frequency (× Nyquist)", "Group delay (samples)", ("group_delay", "Delay"))])
