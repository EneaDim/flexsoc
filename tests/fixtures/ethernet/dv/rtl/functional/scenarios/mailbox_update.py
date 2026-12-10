"""Check coherent TX configuration updates while an actual frame is in flight."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed=1):
    """Build one long frame and two closely queued post-update frames."""
    tx, wire, _, _ = packet_vectors(bytes(i % 256 for i in range(1024)), False)
    next_tx, next_wire, _, _ = packet_vectors(bytes(range(60)), False)

    async def sequence(ctx):
        """Observe pending during transmission and verify the applied IFG on later frames."""
        await configure_link(ctx, 1000)
        observed = ctx.subscribe("wire_tx")
        first = ctx.expect("wire_tx", wire, contiguous=True)

        async def updates():
            """Submit distinct legal requests while the MAC cannot acknowledge them."""
            await ctx.receive(observed)
            await ctx.write("", "IFG", 20)
            await ctx.poll("", "STATUS", 0x20, mask=0x20, timeout_cycles=1000)
            await ctx.write("", "IFG", 24)
            await ctx.check("", "IFG", 24)
            await ctx.check("", "STATUS", 0x3e, mask=0x3f)
            await ctx.check_signals("phy_gmii_tx_clk_o", phy_gmii_tx_en_o=1)

        await ctx.parallel(ctx.send("packet_tx", tx), updates())
        await ctx.wait_checked(first)
        await ctx.poll("", "STATUS", 0x1e, mask=0x3f, timeout_cycles=1000)
        ctx.expect("wire_tx", next_wire, contiguous=True)
        last = ctx.expect("wire_tx", next_wire, min_idle_cycles=24, contiguous=True)
        await ctx.send("packet_tx", next_tx + next_tx)
        await ctx.wait_checked(last)
        await check_events(ctx)

    return Scenario("mailbox_update", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx + next_tx + next_tx},
                    expected={"wire_tx": (), "packet_rx": ()}, clock_periods=link_clocks(1000), seed=seed,
                    requirements=("REQ-CSR-03", "REQ-CSR-05", "REQ-TX-03", "REQ-CDC-01"))
