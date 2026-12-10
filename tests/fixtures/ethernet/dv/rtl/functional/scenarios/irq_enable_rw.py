"""Port the legacy irq_enable_rw CSR stimulus to the native RTL scenario API."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario


def build(seed=1):
    async def sequence(ctx):
        await ctx.write("", "INTR_ENABLE", 7)
        await ctx.check("", "INTR_ENABLE", 7)
        await ctx.write("", "INTR_TEST", 7)
        await ctx.check("", "INTR_STATE", 7)
        await ctx.check_signals("clk_i", intr_tx_underflow_o=1, intr_rx_bad_frame_o=1, intr_rx_bad_fcs_o=1)
        await ctx.write("", "INTR_ENABLE", 0)
        await ctx.check_signals("clk_i", intr_tx_underflow_o=0, intr_rx_bad_frame_o=0, intr_rx_bad_fcs_o=0)
        await ctx.check("", "INTR_ENABLE", 0)
        await ctx.write("", "INTR_STATE", 7)
        await ctx.check("", "INTR_STATE", 0)

    return Scenario("irq_enable_rw", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
