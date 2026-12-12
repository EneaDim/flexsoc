"""Blind convergence against independently generated BPSK and an ISI channel."""
import numpy as np
from scipy.signal import freqz
from demo_model import EqualizerConfig, FixedAdaptiveEqualizer, FloatAdaptiveEqualizer
from utilities.artifacts import plot, save

SCENARIO = "blind_acquisition"


def moving_mse(error, window=256):
    """Calculate trailing-window MSE with a shorter initial window."""
    prefix = np.r_[0., np.cumsum(error**2)]
    end = np.arange(1, len(prefix))
    start = np.maximum(0, end-window)
    return (prefix[end]-prefix[start])/(end-start)


def verify():
    """Measure steady-state MSE and fixed-point/floating-point deviation."""
    for seed in (1, 7, 23):
        # Generate the independent BPSK symbols and a fixed causal ISI channel.
        symbols = np.random.default_rng(seed).choice([-.5, .5], 16384)
        received = np.convolve(symbols, [1, .35, -.15])[:len(symbols)]
        fixed, floating = FixedAdaptiveEqualizer(), FloatAdaptiveEqualizer()
        # Record the fixed-point trajectory, using the authored Q-format scales.
        output, taps, power, gradients, errors = [], [], [], [], []
        for sample in received:
            output.append(fixed.compute(int(round(sample*32768)))/32768)
            taps.append(tuple(fixed.taps))
            power.append(fixed.power/2**30)
            gradients.append(tuple(fixed.gradient))
            errors.append(fixed.last_error/2**15)
        actual = np.asarray(output)
        taps = np.asarray(taps)/2**16
        gradients = np.asarray(gradients)/2**30
        # Run the floating reference independently on the same received samples.
        ideal = np.asarray([floating.compute(v) for v in received])
        # Acceptance is evaluated over the final 1024 samples, not the initial transient.
        before = float(np.mean((received[-1024:]-symbols[-1024:])**2))
        after = float(np.mean((actual[-1024:]-symbols[-1024:])**2))
        deviation = float(np.sqrt(np.mean((actual[-1024:]-ideal[-1024:])**2)))
        assert after < 0.0002 and after < before / 100
        assert deviation < 0.001
        assert fixed.updates > 16000
        # Publish characterization only after the numerical acceptance checks pass.
        columns = {"sample": np.arange(len(symbols)), "input": received, "output": actual,
                   "floating": ideal, "oracle_symbol": symbols, "fixed_float_error": actual-ideal,
                   "mse_before": moving_mse(received-symbols), "mse_after": moving_mse(actual-symbols),
                   "input_power": power, "cma_error": errors,
                   **{f"tap_{k}": taps[:, k] for k in range(taps.shape[1])},
                   **{f"gradient_{k}": gradients[:, k] for k in range(gradients.shape[1])}}
        save(f"blind_acquisition_{seed}",
             {"mse_before": before, "mse_after": after, "fixed_float_rms": deviation,
              "mse_improvement": before/after, "taps": fixed.taps}, columns,
             case=SCENARIO, configuration={"seed": seed, "channel": [1,.35,-.15],
                                            "window_samples": 256, "acceptance_tail": 1024}, plots=[
             plot("Equalization convergence (trailing MSE)", "sample", "Sample index", "MSE (normalized amplitude²)",
                  ("mse_before", "Unequalized"), ("mse_after", "Equalized"), scale="log",
                  limits=[{"value": .0002, "label": "Final-tail MSE limit (reference)"}]),
             plot("Adaptive coefficient evolution", "sample", "Sample index", "Coefficient (Q16 scaled)",
                  *((f"tap_{k}", f"Tap {k}") for k in range(taps.shape[1]))),
             plot("Quantization deviation", "sample", "Sample index", "Fixed − float (normalized amplitude)",
                  ("fixed_float_error", "Fixed − floating")),
             plot("Input power estimate", "sample", "Sample index", "Power (normalized amplitude²)",
                  ("input_power", "Estimated power"), limits=[{"value": 2**-10, "label": "Adaptation gate"}]),
             plot("Input and equalized waveform", "sample", "Sample index", "Normalized amplitude",
                  ("input", "Received"), ("output", "Equalized"), ("oracle_symbol", "Reference symbols")),
             plot("CMA error criterion", "sample", "Sample index", "Error (Q15 scaled)", ("cma_error", "Last computed CMA error")),
             plot("Gradient filter evolution", "sample", "Sample index", "Filtered gradient (Q30 scaled)",
                  *((f"gradient_{k}", f"Gradient {k}") for k in range(gradients.shape[1])))])

        # Analyze the measured final coefficient bank, not an ideal inverse.
        w, channel = freqz([1,.35,-.15], worN=512)
        _, equalized = freqz(np.convolve([1,.35,-.15], taps[-1]), worN=w)
        save(f"channel_response_{seed}", {}, {"frequency": w/np.pi,
             "channel_db": 20*np.log10(np.maximum(abs(channel), 1e-8)),
             "cascade_db": 20*np.log10(np.maximum(abs(equalized), 1e-8))}, case=SCENARIO,
             configuration={"seed": seed, "final_taps": fixed.taps, "db_floor": -160}, plots=[
             plot("Channel magnitude before and after equalization", "frequency", "Normalized frequency (× Nyquist)",
                  "Magnitude (dB)", ("channel_db", "Channel"), ("cascade_db", "Channel × final FIR"),
                  limits=[{"value": 0, "label": "Unity gain reference"}])])

    # Characterization only: no convergence promise outside the acceptance case.
    symbols = np.random.default_rng(1).choice([-.5, .5], 8192)
    received = np.convolve(symbols, [1,.35,-.15])[:len(symbols)]
    shifts = [1, 2, 3, 4, 5, 6]
    mse = []
    for shift in shifts:
        model = FixedAdaptiveEqualizer(EqualizerConfig(step_shift=shift))
        actual = np.asarray([model.compute(int(round(x*32768)))/32768 for x in received])
        mse.append(float(np.mean((actual[-1024:]-symbols[-1024:])**2)))
    save("step_size_sweep", {"characterization_only": True}, {"step_shift": shifts, "mse": mse},
         case=SCENARIO, configuration={"seed": 1, "samples": len(symbols), "tail": 1024}, plots=[
         plot("Step-size sensitivity", "step_shift", "Step shift (2⁻shift)", "Final-tail MSE", ("mse", "Measured MSE"), scale="log")])
