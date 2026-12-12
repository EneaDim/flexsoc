"""Closed-loop QPSK acquisition for both signs of phase and frequency offset."""
import numpy as np
from demo_model import FixedTiming, float_recovery
from utilities.stimulus import qpsk
from utilities.artifacts import plot, save

SCENARIO = "frequency_tracking"


def verify():
    """Check fixed-point phase error, decisions, frequency estimate, and float oracle."""
    seeds = (1, 7, 23)
    impairments = ((1, 1000), (-1, -1000), (1, -1000), (-1, 1000), (0, 0))
    # Independent QPSK source clock supplies the actual phase/frequency truth.
    for seed in seeds:
        for offset, ppm in impairments:
            symbols, samples, true = qpsk(seed, offset, ppm)
            quantized = np.clip(np.rint(np.column_stack([samples.real, samples.imag])*32768),
                                -32768, 32767).astype(int)
            # Track one fresh fixed-point loop per independent impairment.
            model = FixedTiming()
            outputs, positions, frequencies, errors = [], [], [], []
            for i, q in quantized:
                observed = model.compute((int(i), int(q)))
                if observed:
                    outputs.append(observed[0])
                    positions.append(model.position/2**20)
                    frequencies.append(model.integral/2**20)
                    errors.append(model.error/2**30)
            # Compare recovered symbols and timing against independent source truth.
            output = np.asarray(outputs) / 32768
            actual = output[:,0]+1j*output[:,1]
            pos, freq = np.asarray(positions), np.asarray(frequencies)
            err, ref = pos-true[:len(pos)], symbols[:len(pos)]
            ser = float(np.mean((np.sign(actual.real[-256:]) != np.sign(ref.real[-256:])) |
                                (np.sign(actual.imag[-256:]) != np.sign(ref.imag[-256:]))))
            rms = float(np.sqrt(np.mean(err[-256:]**2)))
            ferr = abs(float(np.mean(freq[-256:]))-4*ppm/1e6)
            # Floating-point recovery is a second oracle; tail metrics are
            # steady-state checks, while the maximum bound covers acquisition.
            _, fpos, _ = float_recovery(samples)
            assert len(pos)==len(fpos) and np.max(np.abs(pos[-256:]-fpos[-256:])) < .02
            assert rms < .08 and ferr < .001 and ser == 0
            assert np.max(np.abs(err[1000:])) < .5
            # Publish the full checked numeric trajectory, not just tail metrics.
            save(f"tracking_{seed}_{offset}_{ppm}",
                 {"residual_samples_rms": rms, "frequency_error_samples": ferr, "ser": ser},
                 {"symbol": np.arange(len(pos)), "timing_error_samples": err,
                  "float_timing_error": fpos-true[:len(pos)], "fixed_float_position": pos-fpos,
                  "frequency_estimate": freq, "frequency_reference": np.full(len(pos), 4*ppm/1e6),
                  "ted_error": errors, "i": actual.real, "q": actual.imag}, case=SCENARIO,
                 configuration={"seed": seed, "offset_samples": offset, "frequency_ppm": ppm,
                                "acceptance_tail_symbols": 256}, plots=[
                 plot("Timing acquisition", "symbol", "Symbol index", "Timing error (ADC samples)",
                      ("timing_error_samples", "Fixed-point"), ("float_timing_error", "Floating-point")),
                 plot("Frequency tracking", "symbol", "Symbol index", "Correction (ADC samples/symbol)",
                      ("frequency_estimate", "PI integral"), ("frequency_reference", "Applied offset")),
                 plot("Recovered constellation (all symbols)", "i", "I (normalized amplitude)", "Q (normalized amplitude)",
                      ("q", "Recovered symbols"), kind="scatter", equal_axes=True),
                 plot("Gardner error", "symbol", "Symbol index", "TED error (normalized amplitude²)", ("ted_error", "TED")),
                 plot("Quantization deviation", "symbol", "Symbol index", "Fixed − float (ADC samples)",
                      ("fixed_float_position", "Position error"))])
            # Representative input waveform and phase-folded eye samples. The
            # phase uses the independently known source timing, not a guessed clock.
            if seed == 1 and offset == 1 and ppm == 1000:
                sample_index = np.arange(len(samples))
                phase = ((sample_index + offset)/(4*(1+ppm/1e6))) % 2
                save("input_eye_1_1_1000", {"characterization_only": True},
                     {"sample": sample_index, "eye_phase": phase,
                      "i": quantized[:,0]/32768, "q": quantized[:,1]/32768}, case=SCENARIO,
                     configuration={"seed": seed, "offset_samples": offset, "frequency_ppm": ppm,
                                    "phase_reference": "independent source symbol clock"}, plots=[
                     plot("Received ADC waveform", "sample", "ADC sample index", "Normalized amplitude",
                          ("i", "I"), ("q", "Q")),
                     plot("Phase-folded input eye samples (2 UI)", "eye_phase", "Time (symbol intervals)",
                          "Normalized amplitude", ("i", "I"), ("q", "Q"), kind="scatter")])
