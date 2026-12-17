"""Exercise bounded DFT facts independently from native elaboration."""

import json
from dataclasses import replace

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
from flexsoc.tasks.dv.rtl.dft.checks import run_checks


def design_with_register() -> Design:
    """Describe a direct clock/reset boundary and one sequential endpoint."""
    design = Design()
    design.inputs.update(c="clk", r="rst_n")
    design.types.update(c="logic", r="logic")
    design.registers["q"] = Register("top.q", "c", "r", "posedge", "negedge",
                                     "top.sv", 4, frozenset(), reset_guard_edge="negedge")
    return design


def shift_intent(reset=1, clock=None):
    """Represent already resolved input assumptions, not a native execution."""
    assignments = [{"status": "BOUND_INPUT", "input": "rst_n", "input_value": reset}]
    if clock is not None:
        assignments.append({"status": "BOUND_INPUT", "input": "clk", "input_value": clock})
    return {"mode": {"assignments": assignments},
            "bindings": [{"status": "BOUND_PRIMARY", "domain": "clk"}]}


@pytest.mark.parametrize("intent,status,rule", [
    (None, "REVIEW", "DFT-001"),
    (shift_intent(1), "PASS", None),
    (shift_intent(0), "FAIL", "DFT-002"),
    (shift_intent(1, 0), "FAIL", "DFT-001"),
])
def test_shift_assumptions(intent, status, rule):
    """Separate controllability, reset blocking and absent intent."""
    result = run_checks(design_with_register(), intent)
    assert result["technical_status"] == status
    if rule:
        check = next(check for check in result["checks"] if check["id"] == rule)
        assert check["findings"][0]["destination"]["name"] == "top.q"
        assert check["findings"][0]["finding_id"] == f"{rule}-F001"


def test_incomplete_event_and_reset_guard():
    """Never infer reset quiescence from an incomplete or inconsistent event."""
    design = design_with_register()
    design.registers["q"] = replace(design.registers["q"], events_complete=False)
    result = run_checks(design, shift_intent())
    assert result["technical_status"] == "REVIEW"
    assert result["checks"][2]["finding_count"] == 1
    design.registers["q"] = replace(design.registers["q"], events_complete=True, reset_guard_edge="")
    result = run_checks(design, shift_intent())
    assert result["technical_status"] == "REVIEW"
    assert result["checks"][1]["finding_count"] == 1


def test_public_dft_contract(tmp_path, capsys):
    """Inspect an empty stage, reject invalid actions and avoid implicit Graph execution."""
    cli = FlexSoCCLI()
    assert cli(["dft", "--help"]) == 0
    assert "scan-shift" in capsys.readouterr().out
    assert cli(["dft", "--docs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "DOCUMENTED"
    run = tmp_path / "ip"
    ConfigTask(ConfigRequest("init", run, {"name": "probe"})).run()
    common = ["--ws", str(run), "--isolated"]
    capsys.readouterr()
    assert cli(["dft", "--summary", "--json", *common]) == 0
    assert json.loads(capsys.readouterr().out)["technical_status"] == "NOT_RUN"
    assert cli(["dft", "--summary", "--sdc", "probe.sdc", *common]) == 2
    assert cli(["dft", "--run", "--show", *common]) == 2
    assert cli(["dft", "--run", *common]) != 0
    assert not (run / "dv/rtl/dft").exists()
    assert not (run / "design/rtl/interfaces").exists()


def test_direct_mode_consumption_keeps_other_diagnostics():
    """Consume reset assumptions without concealing unrelated SDC limitations."""
    intent = shift_intent(1)
    intent["mode"]["unapplied_mux_inputs"] = {"rst_n": "unused reset mux", "other": "unused other mux"}
    intent["diagnostics"] = ["unused reset mux", "unused other mux", "unresolved clock"]
    result = run_checks(design_with_register(), intent)
    assert result["direct_mode_inputs"] == ["rst_n"]
    assert result["limitations"] == ["unresolved clock", "unused other mux"]
    assert result["technical_status"] == "REVIEW"


def test_synchronous_reset_and_clock_partitions():
    """Check recognized synchronous resets and retain scan stitching obligations."""
    design = design_with_register()
    design.registers["q"] = replace(design.registers["q"], reset="", reset_edge="",
                                    synchronous_reset="r", synchronous_reset_edge="negedge")
    assert run_checks(design, shift_intent(0))["checks"][3]["status"] == "FAIL"
    assert run_checks(design, shift_intent(1))["checks"][3]["status"] == "PASS"
    design.registers["q2"] = replace(design.registers["q"], name="top.q2", edge="negedge")
    result = run_checks(design, shift_intent(1))
    assert result["checks"][5]["status"] == "REVIEW"
    assert result["clock_partitions"] == [["clk", "negedge"], ["clk", "posedge"]]


def test_unresolved_gate_and_stable_mux():
    """Never infer gate bypass; only an already resolved stable mux can establish the root."""
    design = design_with_register()
    design.inputs["en"] = "enable"
    design.types.update(en="logic", g="logic")
    design.names["g"] = "top.gated_clock"
    design.links["g"].update(("c", "en"))
    design.combinational.add("g")
    design.registers["q"] = replace(design.registers["q"], clock="g")
    result = run_checks(design, shift_intent())
    assert result["checks"][4]["status"] == "REVIEW"
    assert result["checks"][4]["findings"][0]["boundary_inputs"] == ["clk", "enable"]
    # Simulate the shared resolver's already verified stable mux selection.
    design.mode_event_wires["g"] = "c"
    result = run_checks(design, shift_intent())
    assert result["checks"][4]["finding_count"] == 0
    assert result["checks"][0]["status"] == "PASS"


def test_opaque_design_is_not_pass():
    """Keep black-box or latch coverage limitations visible in DFT."""
    design = design_with_register()
    design.limitations.update(("Opaque instance: top.blackbox", "Latch dataflow is conservative at top:5"))
    result = run_checks(design, shift_intent())
    assert result["technical_status"] == "REVIEW"
    assert len(result["limitations"]) == 2
