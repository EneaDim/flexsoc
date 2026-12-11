"""Verify the original RTL and graph algorithms and corrected DV patterns."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

import pytest

from flexsoc.tasks.design.rtl.fsm.generator import Interface


REFERENCE = Path(__file__).with_name("reference")


def test_original_reference(tmp_path):
    """Preserve byte-identical SV and DOT, and independently check every pattern."""
    model = Interface("reference", inputs_dir=REFERENCE, outputs_dir=tmp_path)
    model.read_inputs("fsm_example")
    model.write_sv()
    model.write_gv()
    model.states_walkthrough()
    model.write_patterns()
    expected_hashes = {
        "fsm_example.sv": "35c19fa9d671827998bb932a86ad86412a9e61f742d99692c2cd1595ff257ecf",
        "fsm_example_pkg.sv": "801f85e9bbc5a4ee872f0e9f374fad7d617adc360a78154e5c99e66a6dcd12f6",
        "fsm_example.gv": "a2b546b9ade6355a87652fb987068b028236f50d22999ae390f188392d327e3c",
    }
    for name, digest in expected_hashes.items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest
    patterns = json.loads((tmp_path / "fsm_example_patterns.json").read_text())
    assert len(model.states) == 10
    assert len(model.signals) == 14
    assert len(patterns) == 28
    assert len({(p["from"], p["to"]) for p in patterns}) == 16
    # Independent reference transition semantics; do not use the generator evaluator.
    state = "RESET"
    outputs = {"RESET": (1, 0, 0, 0, 0), "IDLE": (0, 0, 0, 0, 0),
               "WAIT_CMD": (1, 0, 0, 0, 0), "PREFETCH": (1, 0, 0, 0, 1),
               "EXECUTE": (1, 1, 0, 0, 0), "WRITEBACK": (1, 1, 0, 0, 0),
               "FLUSH": (1, 0, 0, 0, 1), "ERROR": (0, 0, 1, 0, 1),
               "LOW_POWER": (0, 0, 0, 1, 0), "SHUTDOWN": (0, 0, 1, 0, 1)}
    for pattern in patterns:
        assert pattern["from"] == state
        i = pattern["inputs"]
        assert set(i) == set(model.signals)
        candidates = {
            "RESET": [(i["reset_done_i"], "IDLE")],
            "IDLE": [(i["cmd_pending_i"], "WAIT_CMD"), (i["sleep_req_i"], "LOW_POWER")],
            "LOW_POWER": [(i["wake_i"], "IDLE")],
            "WAIT_CMD": [(i["cmd_valid_i"] and not i["flush_req_i"], "PREFETCH"),
                         (i["flush_req_i"], "FLUSH")],
            "PREFETCH": [(i["prefetch_done_i"], "EXECUTE")],
            "EXECUTE": [(i["exec_done_i"] and not i["error_i"], "WRITEBACK"),
                        (i["error_i"], "ERROR")],
            "WRITEBACK": [(i["writeback_done_i"] and not i["cmd_pending_i"], "IDLE"),
                          (i["writeback_done_i"] and i["cmd_pending_i"], "WAIT_CMD")],
            "FLUSH": [(i["flush_done_i"] and not i["cmd_pending_i"], "IDLE"),
                      (i["flush_done_i"] and i["cmd_pending_i"], "WAIT_CMD")],
            "ERROR": [(i["fatal_error_i"], "SHUTDOWN"),
                      (i["clear_error_i"] and not i["fatal_error_i"], "IDLE")],
            "SHUTDOWN": [(i["restart_i"], "RESET")],
        }
        state = next((dest for active, dest in candidates[state] if active), state)
        assert state == pattern["to"]
        assert pattern["expected"] == {
            "state_o": list(outputs).index(state),
            **dict(zip(("busy_o", "valid_o", "error_o", "low_power_o", "dbg_o"), outputs[state]))}
    assert state == "RESET"


def model_for(tmp_path, transitions, states="StateName,busy_o\nA,0\nB,1\n"):
    """Create a small authored specification and return its generator."""
    (tmp_path / "demo.txt").write_text(transitions)
    (tmp_path / "demo.csv").write_text(states)
    model = Interface("demo", inputs_dir=tmp_path, outputs_dir=tmp_path)
    model.read_inputs("demo")
    return model


def test_parallel_edges_and_priority(tmp_path):
    """Cover both parallel edges and exercise the lower priority only when legal."""
    model = model_for(tmp_path, 'A -> B : "a & b";\nA -> B : "b";\nB -> A : "1";\n')
    model.states_walkthrough()
    assert len(model.patterns) == 4
    guards = {p["condition"]: p["inputs"] for p in model.patterns if p["from"] == "A"}
    assert guards == {"a & b": {"a": 1, "b": 1}, "b": {"a": 0, "b": 1}}


@pytest.mark.parametrize("guard", ["a & ~a", "a + b", "a[0]", "f(a)", "0x1", "a # comment"])
def test_invalid_guard(tmp_path, guard):
    """Reject impossible or unsupported expressions before generation."""
    with pytest.raises(ValueError):
        model_for(tmp_path, f'A -> B : "{guard}";\nB -> A : "1";\n')


@pytest.mark.parametrize("transitions", [
    'A -> B : "a";\nA -> B : "a & b";\nB -> A : "1";\n',
    'A -> B : "1";\nA -> A : "a";\nB -> A : "1";\n',
    'A -> B : "a";\n',
    'A -> C : "a";\nB -> A : "1";\n',
])
def test_uncoverable_transitions(tmp_path, transitions):
    """Reject shadowed, disconnected or unknown transitions rather than claim coverage."""
    with pytest.raises(ValueError):
        model_for(tmp_path, transitions)


@pytest.mark.parametrize("states", ["StateName,busy_o\nA,2\nB,1\n",
                                     "StateName,busy_o\nA,0\nA,1\nB,1\n",
                                     "StateName,busy_o\nA,\nB,1\n"])
def test_invalid_csv(tmp_path, states):
    """Reject invalid output values, duplicated states and missing cells."""
    with pytest.raises(ValueError):
        model_for(tmp_path, 'A -> B : "a";\nB -> A : "1";', states)


def test_hash_seed_determinism(tmp_path):
    """Generate real outputs in independent interpreters under different hash seeds."""
    script = ("from pathlib import Path; from flexsoc.tasks.design.rtl.fsm.generator import Interface; "
              "import sys; m=Interface('ref', inputs_dir=Path(sys.argv[1]), "
              "outputs_dir=Path(sys.argv[2])); m.read_inputs('fsm_example'); "
              "m.write_sv(); m.write_gv(); m.states_walkthrough(); m.write_patterns()")
    outputs = []
    for seed in (1, 7, 42):
        directory = tmp_path / str(seed)
        subprocess.run([sys.executable, "-c", script, str(REFERENCE), str(directory)],
                       env={**os.environ, "PYTHONHASHSEED": str(seed),
                            "PYTHONPATH": str(Path(__file__).resolve().parents[5] / "src")},
                       check=True)
        outputs.append({p.name: p.read_bytes() for p in directory.iterdir()})
    assert outputs[0] == outputs[1] == outputs[2]


def test_single_bit_literal_and_operator_precedence(tmp_path):
    """Keep boolean truth tables aligned with sized SystemVerilog bitwise guards."""
    model = model_for(tmp_path, 'A -> B : "~0 & (a xor b | c)";\nB -> A : "1";\n')
    model.write_sv()
    model.states_walkthrough()
    assert "if (~1'b0 & ( a ^ b | c ))" in (tmp_path / "demo.sv").read_text()
    first = model.patterns[0]
    assert first["inputs"] == {"a": 0, "b": 0, "c": 1}
