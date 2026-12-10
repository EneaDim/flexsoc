"""Port the legacy control_rw CSR stimulus to the native RTL scenario API."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario


def build(seed=1):
    async def sequence(ctx):
        await ctx.drive("clk_i", phy_speed_i=2, phy_speed_valid_i=1)
        # Exercise each enable independently and require mailbox completion.
        for control in (1, 2, 3, 0):
            await ctx.write("", "CTRL", control)
            await ctx.check("", "CTRL", control)
            await ctx.poll("", "STATUS", 0x06 | (control << 3), mask=0x3f,
                           timeout_cycles=1000)

    return Scenario("control_rw", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
