"""Exercise the reset-to-idle transition and a stable idle state."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from fsm_ip_model import inputs, outputs


# Live DUT sequence: bind the actual hardware and execute the authored checks.
async def sequence(tb: Testbench) -> None:
    """Check reset, one functional transition and a hold."""
    await tb.check_signals("clk_i", **outputs("RESET"))
    await tb.drive("clk_i", **inputs("reset_done_i"))
    await tb.check_signals("clk_i", **outputs("IDLE"))
    await tb.drive("clk_i", **inputs())
    await tb.check_signals("clk_i", **outputs("IDLE"))


# Scenario contract: construct the plan without starting a simulator.
def build(seed=1):
    """Return the basic functional smoke workload."""
    return Scenario(name="smoke", sequence=sequence, seed=seed, requirements=("FSM-RST-001",))
