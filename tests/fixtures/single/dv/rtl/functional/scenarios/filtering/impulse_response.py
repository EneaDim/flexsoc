"""Replay the verified Model impulse through the actual RTL transport."""
from pathlib import Path

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from flexsoc.tasks.dv.vectors import load_verified_vectors, wire_records
from ..equalizer import EqualizerConfig, FixedAdaptiveEqualizer, check_snapshot, configuration


def build(seed=1):
    """Use the Model artifact as the output oracle, never the RTL response."""
    # 1. Load the verified Model workload and check the hardware data format.
    run = Path(__file__).resolve().parents[5]
    vector = load_verified_vectors(run, "impulse_response", seed)
    data = vector.data
    numeric = dict(data["configuration"])
    taps = tuple(numeric.pop("initial_taps"))
    cfg = EqualizerConfig(**numeric)
    if cfg.adapt or cfg.sample_width != 16 or cfg.tap_width != 18:
        raise ValueError("impulse replay requires the frozen Q15/Q16 hardware contract")
    for direction, stream, field in (("inputs", "samples_in", "sample"),
                                     ("expected", "samples_out", "result")):
        if data[direction][stream]["fields"] != {field: {"width": 16, "signed": True}}:
            raise ValueError("impulse vector fields must be signed Q15 codes")
    # Convert the sealed transactions to wire bit patterns; do not recalculate the oracle.
    inputs = wire_records(data["inputs"]["samples_in"])
    expected = wire_records(data["expected"]["samples_out"])
    if len(inputs) != len(expected):
        raise ValueError("impulse replay requires one result per input")
    # Preserve the existing CSR snapshot checks. The local model predicts only
    # the internal counters/tap state; all output transfers use sealed vectors.
    reference = FixedAdaptiveEqualizer(cfg, taps)
    for record in data["inputs"]["samples_in"]["records"]:
        reference.compute(record["sample"])

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Check every output transfer and the final coherent CSR snapshot."""
        await tb.send("samples_in")
        await tb.wait_checked("samples_out")
        await check_snapshot(tb, reference, expected[-1]["result"])

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        "impulse_response", sequence, seed=seed, model_vector=vector,
        model_config=numeric,
        rtl_parameters={"NumTaps": cfg.taps} if cfg.taps != 8 else {},
        csr_config=configuration(cfg, taps),
        inputs={"samples_in": inputs},
        expected={"samples_out": (StreamExpectation(expected),)},
        timeout_us=max(1000, len(inputs) * 2),
    )
