"""Exercise the complete authored FSM IP through real CLI and native tools."""
import importlib.util
import shutil

import pytest

from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY


FIXTURE = REPOSITORY / "tests/fixtures/fsm"
INTERFACE = "reg_iface"
# Each observation checks the encoded state and five status outputs.
SCENARIOS = {
    "fsm_controller_transitions": 38 * 6,
    "controller_contract": 14 * 6,
    "smoke": 3 * 6,
}


def command(run, *args, expected=0):
    """Use the installed public CLI in a separate process for every operation."""
    return CLIClient(external=True).execute(
        *args, "--ws", run, "--isolated", "--json").require(expected).json()


def l1_roundtrip(tmp_path):
    """Create and reload a qualified L1 model checkpoint before generating RTL."""
    run = tmp_path / "authored"
    command(run, "config", "--init", "--name", "fsm_ip", "--version", "1.0.0")
    shutil.copyfile(FIXTURE / "config/settings.json", run / ".fx/settings.json")
    for section in ("spec", "design/model", "dv/model"):
        shutil.copytree(FIXTURE / section, run / section, dirs_exist_ok=True)
    for stage in ("config", "spec", "model", "mtest"):
        command(run, stage, "--validate")
    result = command(run, "mtest", "--run")
    assert result["status"] == "PASS"
    assert result["cases"] == {name: "PASS" for name in (
        "test_reset_and_hold", "test_transition_contract", "test_priority")}
    trace = command(run, "trace", "--run", "--level", "L1")
    assert trace["freshness"] == "CLEAN" and not trace["issues"]
    decision = command(run, "qualify", "--run", "--level", "L1", "--itf", INTERFACE)
    assert decision["status"] == "QUALIFIED"
    library = tmp_path / "library"
    command(run, "package", "--save", "--level", "L1", "--itf", INTERFACE, "--library", library)
    restored = tmp_path / "restored"
    release = library / "fsm_ip/1.0.0"
    shutil.rmtree(run)
    result = command(restored, "package", "--load", release, "--level", "L1", "--itf", INTERFACE)
    assert result["qualification"] == "QUALIFIED"
    assert command(restored, "qualify", "--show", "--level", "L1", "--itf", INTERFACE)["status"] == "QUALIFIED"
    return restored


@pytest.mark.e2e
def test_fsm_l1_release(tmp_path):
    """Qualify and restore the independent functional reference through real pytest."""
    l1_roundtrip(tmp_path)


@pytest.mark.eda
@pytest.mark.e2e
def test_fsm_native_l2_candidate(tmp_path):
    """Run actual RTL tests and structural gates, then expose the current CSR-only L2 blocker."""
    tools = ("fx", "slang", "verilator", "verilator_coverage", "cocotb-config", "make")
    modules = ("cocotb", "hjson", "mako", "mistletoe")
    missing = [name for name in tools if shutil.which(name) is None]
    missing += [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("native FSM prerequisites unavailable: " + ", ".join(missing))
    run = l1_roundtrip(tmp_path)
    for section in ("design/rtl/fsm", "dv/rtl/functional"):
        shutil.copytree(FIXTURE / section, run / section, dirs_exist_ok=True)
    command(run, "fsm", "--name", "controller", "--validate")
    generated = command(run, "fsm", "--name", "controller", "--run", "--publish-rtl", "--publish-dv")
    assert generated["details"] == {"steps": 28, "transitions": 16}
    command(run, "rtl", "--validate")
    for stage, action in (("rtl", "--top"), ("flist", "--run"), ("flist", "--validate"),
                          ("graph", "--run"), ("graph", "--validate"),
                          ("sdc", "--run"), ("sdc", "--validate")):
        command(run, stage, action, "--itf", INTERFACE)
    for action in ("--run", "--validate"):
        command(run, "lint", action, "--tool", "slang", "--itf", INTERFACE)
    open_gates = set()
    for stage in ("cdc", "rdc"):
        command(run, stage, "--run", "--itf", INTERFACE)
        command(run, stage, "--validate", "--itf", INTERFACE)
        result = command(run, stage, "--summary", "--itf", INTERFACE)
        assert result["technical_status"] in {"PASS", "REVIEW"}, result
        assert (result["freshness"], result["integrity"], result["upstream"]) == (
            "CLEAN", "VERIFIED", "CLEAN"), result
        # External reset-release synchronization is an actual integration
        # obligation, not a proof established by a synchronous simulation.
        review = result["review"]
        assert review["status"] in {"PASS", "OPEN"}, result
        assert not any(t["blocked"] or t["status"] == "PASS_REVIEWED" for t in review["targets"])
        if review["status"] == "OPEN":
            open_gates.add(f"{INTERFACE} / {stage.upper()}")
        if stage == "rdc":
            assert any(t["check"] == "RDC-005" for t in review["targets"]), result
        command(run, stage, "--summary", "--require-closed", "--itf", INTERFACE,
                expected=1 if review["status"] == "OPEN" else 0)
    command(run, "tb", "--setup", "--itf", INTERFACE)
    command(run, "tb", "--validate", "--itf", INTERFACE)
    accepted = command(run, "rtest", "--validate")
    assert set(accepted["tests"]) == set(SCENARIOS)
    for name, minimum_checks in SCENARIOS.items():
        command(run, "rtest", "--run", "--itf", INTERFACE, "--test", name, "--coverage")
        result = command(run, "rtest", "--show", "--itf", INTERFACE, "--test", name)
        assert result["status"] == "PASS" and result["evidence_state"] == "CLEAN"
        assert result["checks_failed"] == 0
        assert result["checks_executed"] >= minimum_checks
    trace = command(run, "trace", "--run", "--level", "L2", "--itf", INTERFACE)
    assert not trace["issues"] and trace["rtl_covered"] == trace["rtl_required"] > 0
    command(run, "coverage", "--run", "--itf", INTERFACE)
    command(run, "coverage", "--validate", "--itf", INTERFACE)
    coverage = command(run, "coverage", "--summary", "--itf", INTERFACE)
    assert (coverage["status"], coverage["freshness"], coverage["integrity"]) == (
        "PASS", "CLEAN", "VERIFIED")
    assert set(coverage["scenarios"]) == set(SCENARIOS) and coverage["total"]["total"] > 0
    command(run, "formal", "--setup")
    command(run, "formal", "--validate")
    formal = command(run, "formal", "--summary", "--scope", "csr", "--itf", INTERFACE)
    assert formal["acceptance"] == "NOT_ELIGIBLE" and not formal["targets"]
    # The current L2 policy requires eligible CSR proofs even for CSR-free IP.
    # No proof or qualification outcome is fabricated to make this fixture green.
    decision = command(run, "qualify", "--run", "--level", "L2", "--itf", INTERFACE, expected=1)
    assert decision["status"] == "FAILED"
    assert {name for name, state in decision["checks"].items() if state == "FAIL"} == {
        f"{INTERFACE} / Formal"} | open_gates, decision
