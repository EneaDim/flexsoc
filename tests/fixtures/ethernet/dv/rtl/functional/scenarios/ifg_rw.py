"""Port the legacy ifg_rw CSR stimulus to the native RTL scenario API."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario


def build(seed=1):
    async def sequence(ctx):
        for gap in (16, 12):
            await ctx.write("", "IFG", gap)
            await ctx.check("", "IFG", gap)
            # STATUS.CFG_PENDING must clear before relying on the new value.
            # gmii_ifg_20 separately checks the actual on-wire minimum gap.
            await ctx.poll("", "STATUS", 0, mask=0x20, timeout_cycles=1000)

    return Scenario("ifg_rw", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
