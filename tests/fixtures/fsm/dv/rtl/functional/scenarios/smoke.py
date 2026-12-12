"""Exercise the reset-to-idle transition and a stable idle state."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from fsm_ip_model import inputs, outputs


async def sequence(ctx):
    """Check reset, one functional transition and a hold."""
    await ctx.check_signals("clk_i", **outputs("RESET"))
    await ctx.drive("clk_i", **inputs("reset_done_i"))
    await ctx.check_signals("clk_i", **outputs("IDLE"))
    await ctx.drive("clk_i", **inputs())
    await ctx.check_signals("clk_i", **outputs("IDLE"))


def build(seed=1):
    """Return the basic functional smoke workload."""
    return Scenario(name="smoke", sequence=sequence, seed=seed, requirements=("FSM-RST-001",))
