"""Impulse response and signed rounding against hand-computed FIR outputs."""
import json
import os
from dataclasses import asdict
from pathlib import Path

from demo_model import EqualizerConfig, FixedAdaptiveEqualizer
from dsp_model.arithmetic.fixed import round_shift
from dsp_model.filtering.fir import fir_sample
from utilities.artifacts import plot, save

SCENARIO = "impulse_response"


def verify():
    """Check tap order, rounding ties, negative samples, and reset."""
    # 1. Known-answer configuration, stimulus and oracle.
    # Freeze adaptation so the signed Q15 impulse exposes the Q16 tap order.
    config = EqualizerConfig(adapt=False)
    taps = (32768, -16384, 8192, 0, 0, 0, 0, 0)
    # Exercise the complete ten-transfer RTL workload. The last seven
    # outputs must remain zero after the nonzero taps have been exhausted.
    samples = (16384, *([0] * 9))
    expected = [8192, -4096, 2048, *([0] * 7)]

    # 2. Execute the numerical model and verify independent expectations.
    model = FixedAdaptiveEqualizer(config, taps)
    observed = [model.compute(sample) for sample in samples]
    assert observed == expected

    # Reset must discard the previous sample history before the negative impulse.
    model.reset()
    assert model.compute(-16384) == -8192

    # Ties round to the nearest even integer, including negative values.
    ties = (-5, -3, -1, 1, 3, 5)
    assert [round_shift(value, 1) for value in ties] == [-2, -2, 0, 0, 2, 2]

    # Check the FIR component independently of the adaptive equalizer wrapper.
    output, delay, clips = fir_sample(16384, [0, 0], [32768, -16384], EqualizerConfig(taps=2))
    assert (output, delay, clips) == (8192, [16384, 0], 0)

    # 3. Engineering plot and portable vector export after checks.
    # Publish only the already checked impulse response for engineering review.
    save(
        "impulse_response", {"rounding": "nearest ties-to-even"},
        {"sample": [0, 1, 2, 3], "output": observed[:4]}, case=SCENARIO,
        plots=[plot("FIR impulse response", "sample", "Sample index",
                    "Output (signed Q15 code)", ("output", "Checked response"))],
    )

    # Export the exact checked transactions, not values recomputed by the
    # RTL test. Keep the existing four-point engineering plot unchanged.
    artifacts = os.environ.get("FLEXSOC_MODEL_ARTIFACTS")
    if artifacts:
        data = {
            "schema": 1,
            "case": SCENARIO,
            "seed": 1,  # This known-answer test is deterministic.
            "configuration": {**asdict(config), "initial_taps": list(taps)},
            "inputs": {
                "samples_in": {
                    "fields": {"sample": {"width": config.sample_width, "signed": True}},
                    "records": [{"sample": sample} for sample in samples],
                },
            },
            "expected": {
                "samples_out": {
                    "fields": {"result": {"width": config.sample_width, "signed": True}},
                    "records": [{"result": result} for result in expected],
                },
            },
        }
        path = Path(artifacts) / "vectors" / f"{data['case']}-{data['seed']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
