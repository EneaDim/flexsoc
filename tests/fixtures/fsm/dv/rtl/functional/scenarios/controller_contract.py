"""Verify concurrent events and reset from an active state against the model."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from fsm_ip_model import inputs, outputs, step


async def sequence(ctx):
    """Check the independent priority sequence, then reset from WAIT_CMD."""
    state = "RESET"
    await ctx.check_signals("clk_i", **outputs(state))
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
        await ctx.drive("clk_i", **vector)
        await ctx.check_signals("clk_i", **outputs(destination))
    await ctx.drive("clk_i", **inputs())
    await ctx.check_signals("clk_i", **outputs("WAIT_CMD"))
    await ctx.reset("rst_ni")
    await ctx.check_signals("clk_i", **outputs("RESET"))


def build(seed=1):
    """Construct an independent native Scenario for the specified priority checks."""
    return Scenario(name="controller_contract", sequence=sequence, seed=seed,
                    requirements=("FSM-RST-001", "FSM-PRIO-001"))
