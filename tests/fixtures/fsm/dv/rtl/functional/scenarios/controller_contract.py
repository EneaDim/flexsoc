"""Verify concurrent events and reset from an active state against the model."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from fsm_ip_model import inputs, outputs, step


# Live DUT sequence: bind the actual hardware and execute the authored checks.
async def sequence(tb: Testbench) -> None:
    """Check the independent priority sequence, then reset from WAIT_CMD."""
    state = "RESET"
    await tb.check_signals("clk_i", **outputs(state))
    for active, destination in (
        (("reset_done_i",), "IDLE"),
        (("cmd_pending_i", "sleep_req_i"), "WAIT_CMD"),
        (("cmd_valid_i", "flush_req_i"), "FLUSH"),
        (("flush_done_i", "cmd_pending_i"), "WAIT_CMD"),
        (("cmd_valid_i",), "PREFETCH"),
        (("prefetch_done_i",), "EXECUTE"),
        (("exec_done_i", "error_i"), "ERROR"),
        (("clear_error_i", "fatal_error_i"), "SHUTDOWN"),
        (("restart_i",), "RESET"),
        (("reset_done_i",), "IDLE"),
        (("cmd_pending_i",), "WAIT_CMD"),
    ):
        vector = inputs(*active)
        state = step(state, vector)
        assert state == destination
        await tb.drive("clk_i", **vector)
        await tb.check_signals("clk_i", **outputs(destination))
    await tb.drive("clk_i", **inputs())
    await tb.check_signals("clk_i", **outputs("WAIT_CMD"))
    await tb.reset("rst_ni")
    await tb.check_signals("clk_i", **outputs("RESET"))


# Scenario contract: construct the plan without starting a simulator.
def build(seed=1):
    """Construct an independent native Scenario for the specified priority checks."""
    return Scenario(name="controller_contract", sequence=sequence, seed=seed,
                    requirements=("FSM-RST-001", "FSM-PRIO-001"))
