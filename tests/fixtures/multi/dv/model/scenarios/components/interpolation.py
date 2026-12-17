"""Independent complex interpolation known-answer vectors."""
import json
import os
from dataclasses import asdict
from pathlib import Path

from demo_model import FixedTiming, TimingConfig, interpolate

SCENARIO = "interpolation"


def verify():
    """Check shared fraction and signed rounding on both channels."""
    # 1. Component-level signed interpolation known answers.
    config = TimingConfig()
    left, right = (-100, 200), (100, -200)
    # Half and quarter of one Q20 input-sample interval, respectively.
    assert interpolate(left, right, 1 << 19, config) == (0, 0)
    assert interpolate(left, right, 1 << 18, config) == (-50, 100)
    # Zero phase selects the left sample exactly, including signed extremes.
    assert interpolate((-32768, 32767), (32767, -32768), 0, config) == (-32768, 32767)

    # 2. Complete functional workload and independent expected symbols.
    # The complete ADC ramp crosses six two-sample gearbox words. With
    # tracking disabled, the three symbol positions are 0.5, 4.5 and 8.5.
    # These are hand-computed I/Q averages, independent of FixedTiming.
    config = TimingConfig(initial_phase=1 << 19, enable=False)
    samples = [(k * 2000 - 8000, 6000 - k * 1000) for k in range(12)]
    expected = [(-7000, 5500), (1000, 1500), (9000, -2500)]
    model = FixedTiming(config)
    observed = [symbol for sample in samples for symbol in model.compute(sample)]
    assert observed == expected

    # 3. Portable vector export after checking the complete workload.
    # Export only the already verified stream. Clock and gearbox timing are
    # still authored by the RTL scenario, not the numerical Model Test.
    artifacts = os.environ.get("FLEXSOC_MODEL_ARTIFACTS")
    if artifacts:
        fields = {name: {"width": config.sample_width, "signed": True} for name in ("i", "q")}
        data = {
            "schema": 1,
            "case": SCENARIO,
            "seed": 1,
            "configuration": asdict(config),
            "inputs": {"adc_in": {"fields": fields, "records": [{"i": i, "q": q} for i, q in samples]}},
            "expected": {"symbols_out": {"fields": fields,
                                         "records": [{"i": i, "q": q} for i, q in expected]}},
        }
        path = Path(artifacts) / "vectors" / f"{data['case']}-{data['seed']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
