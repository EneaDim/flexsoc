"""Port the legacy reset_defaults CSR stimulus to the native RTL scenario API."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario


def build(seed=1):
    async def sequence(ctx):
        await ctx.reset(cycles=8)
        await ctx.check("", "CTRL", 0)
        await ctx.check("", "IFG", 12)
        await ctx.check("", "INTR_ENABLE", 0)
        await ctx.check("", "INTR_STATE", 0)
        for register in ("TX_UNDERFLOW_COUNT", "RX_BAD_FRAME_COUNT", "RX_BAD_FCS_COUNT"):
            await ctx.check("", register, 0)

    return Scenario("reset_defaults", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
