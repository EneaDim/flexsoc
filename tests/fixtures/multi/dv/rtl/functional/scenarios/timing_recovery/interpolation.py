"""Replay verified I/Q interpolation through the actual ADC transport."""
from pathlib import Path

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from flexsoc.tasks.dv.vectors import load_verified_vectors, wire_records
from ..timing import FixedTiming, TimingConfig, check_snapshot, configuration


def build(seed=1):
    """Freeze loop correction and replay the Model's checked complex ramp."""
    # 1. Load the verified Model workload and check the hardware data format.
    run = Path(__file__).resolve().parents[5]
    vector = load_verified_vectors(run, "interpolation", seed)
    data = vector.data
    cfg = TimingConfig(**data["configuration"])
    factor = 2
    if cfg.enable or cfg.sample_width != 16 or cfg.phase_frac != 20:
        raise ValueError("interpolation replay requires the frozen Q15/Q20 hardware contract")
    fields = {name: {"width": 16, "signed": True} for name in ("i", "q")}
    for direction, stream in (("inputs", "adc_in"), ("expected", "symbols_out")):
        if data[direction][stream]["fields"] != fields:
            raise ValueError("interpolation vector fields must be signed I/Q codes")
    # Convert the sealed transactions to wire bit patterns; do not recalculate the oracle.
    vectors = wire_records(data["inputs"]["adc_in"])
    expected = wire_records(data["expected"]["symbols_out"])
    if len(vectors) % factor:
        raise ValueError("interpolation replay requires complete gearbox words")
    # Compute only the reference state needed for the original CSR checks;
    # the output scoreboard consumes the sealed Model expectations directly.
    model = FixedTiming(cfg)
    for record in data["inputs"]["adc_in"]["records"]:
        model.compute((record["i"], record["q"]))

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Verify every output transfer and the two local CSR snapshots."""
        await tb.send("adc_in")
        await tb.wait_checked("symbols_out")
        await check_snapshot(tb, model, len(vectors), False)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        "interpolation", sequence, seed=seed, model_vector=vector,
        model_config=data["configuration"],
        rtl_parameters={"GearboxFactor": factor, "SamplesPerSymbol": cfg.samples_per_symbol},
        csr_config=configuration(cfg, False), inputs={"adc_in": vectors},
        expected={"symbols_out": (StreamExpectation(expected),)},
        timeout_us=max(1000, len(vectors)),
    )
