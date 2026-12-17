"""Check numerical comparison without treating component tests as RTL simulation."""
import json
from types import SimpleNamespace

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import RunArtifacts, Scoreboard, StreamBinding, StreamExpectation
from flexsoc.templates.dv.rtl.functional.support.export import validate_vectors, wire_records
from flexsoc.tasks.dv.model.tests import write_vectors


def policy(**changes):
    """Use a signed eight-bit fixed-point field with four fractional bits."""
    return {"width": 8, "signed": True, "fractional_bits": 4,
            "atol": 0.0625, "rtol": 0.0, **changes}


def test_signed_boundary_and_exact_flag():
    """A numerical tolerance does not weaken exact protocol fields."""
    frame = StreamExpectation(({"data": -0.9375, "last": 1},), numeric={"data": policy()})
    board = Scoreboard()
    board.expect("out", frame)
    board.observe("out", {"data": 0xf0, "last": 1}, 0)
    board.finish()
    assert board.metrics()["passed_checks"] == 2
    for payload in ({"data": 0xef, "last": 1}, {"data": 0xf0, "last": 0}):
        board.expect("out", frame)
        with pytest.raises(AssertionError):
            board.observe("out", payload, 0)


def test_relative_tolerance_and_policy_snapshot():
    """A later configuration cannot change the pending numerical bound."""
    fmt = policy(atol=0.0, rtol=0.125)
    frame = StreamExpectation(({"data": 2.0},), numeric={"data": fmt})
    board = Scoreboard()
    board.expect("out", frame)
    fmt["rtol"] = 0.0
    board.observe("out", {"data": 36}, 0)
    board.expect("out", frame)
    with pytest.raises(AssertionError, match="limit="):
        board.observe("out", {"data": 36}, 0)


@pytest.mark.parametrize("changes", [{"atol": -1}, {"rtol": float('inf')}, {"atol": True},
                                      {"fractional_bits": 9}, {"signed": 1}, {"width": 0}])
def test_invalid_policy(changes):
    """Reject malformed or unbounded comparisons before driving the DUT."""
    with pytest.raises(ValueError):
        StreamExpectation(({"data": 1.0},), numeric={"data": policy(**changes)})


@pytest.mark.parametrize("value", [float('nan'), float('inf'), True, "1"])
def test_invalid_reference(value):
    """Do not coerce invalid mathematical references."""
    with pytest.raises(ValueError, match="numerical reference"):
        StreamExpectation(({"data": value},), numeric={"data": policy()})


def test_elaborated_width():
    """Check the declared numerical representation against the bound handle."""
    binding = StreamBinding("clk", "valid", None, {"data": "sample"})
    dut = SimpleNamespace(sample=[0] * 8)
    binding.validate_records(dut, ({"data": -1.5},), numeric={"data": policy()})
    with pytest.raises(ValueError, match="8-bit pin"):
        binding.validate_records(dut, ({"data": -1.5},), numeric={"data": policy(width=16)})


def test_portable_numerical_vector_and_export(tmp_path):
    """Keep mathematical references separate from observed raw bits."""
    output = {"fields": {"data": policy(), "last": {"width": 1, "signed": False}},
              "records": [{"data": -0.9375, "last": 1}]}
    data = {"schema": 2, "case": "numeric", "seed": 1, "configuration": {},
            "inputs": {"in": {"fields": {"data": {"width": 8, "signed": True}},
                              "records": [{"data": -1}]}}, "expected": {"out": output}}
    assert json.loads(write_vectors(tmp_path, data).read_text()) == data
    with pytest.raises(ValueError):
        wire_records(output)
    with pytest.raises(ValueError):
        validate_vectors({**data, "schema": 1})
    with pytest.raises(ValueError):
        validate_vectors({**data, "inputs": {"in": output}})
    frame = StreamExpectation.from_vector(output)
    assert frame.records == ({"data": -0.9375, "last": 1},)
    assert frame.numeric == {"data": policy()}
    recorder = RunArtifacts(None, SimpleNamespace(monitors={}))
    recorder.root = tmp_path / "rtl"
    recorder.widths = {"out": {"data": 8, "last": 1}}
    recorder.expectation("out", frame, 3)
    recorder.record("actual", "out", {"data": 0xf0, "last": 1})
    row = json.loads((recorder.root / "expected/out.numeric.jsonl").read_text())
    assert row == {"ordinal": 3, "reference": frame.records[0], "numeric": frame.numeric}
    assert json.loads((recorder.root / "actual/out.jsonl").read_text()) == {"data": 240, "last": 1}
