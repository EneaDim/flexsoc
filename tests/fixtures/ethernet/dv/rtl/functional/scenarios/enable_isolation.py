"""Check independent TX/RX enables at the packet boundaries, not only CSR readback."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed=1):
    """Build disabled-RX, disabled-TX and re-enable transfers."""
    tx, wire, _, _ = packet_vectors(bytes(range(60)), False)
    _, _, rx_wire, rx = packet_vectors(bytes(range(60, 120)), False)

    async def sequence(ctx):
        """Require actual suppression and recovery of each independent datapath."""
        await configure_link(ctx, 1000, control=1)
        ticket = ctx.expect("wire_tx", wire, contiguous=True)
        await ctx.parallel(ctx.send("packet_tx"), ctx.send("wire_rx"))
        await ctx.wait_checked(ticket)
        # RX must not produce any packet while disabled, including pipeline drain.
        await ctx.wait_cycles("rx_clk_o", 12)
        await ctx.write("", "CTRL", 2)
        await ctx.poll("", "STATUS", 0x16, mask=0x3f, timeout_cycles=1000)
        rx_ticket = ctx.expect("packet_rx", rx, contiguous=True)

        async def receive_and_enable():
            """Hold an offered TX frame stalled while the enabled RX receives a frame."""
            await ctx.wait_cycles("tx_clk_o", 8)
            await ctx.check_signals("tx_clk_o", tx_ready_o=0, phy_gmii_tx_en_o=0)
            await ctx.send("wire_rx")
            await ctx.wait_checked(rx_ticket)
            await ctx.check_signals("tx_clk_o", tx_ready_o=0, phy_gmii_tx_en_o=0)
            ctx.expect("wire_tx", wire, contiguous=True)
            await ctx.write("", "CTRL", 3)
            await ctx.poll("", "STATUS", 0x1e, mask=0x3f, timeout_cycles=1000)

        # Native source holds valid, data, last and error until actual ready.
        await ctx.parallel(ctx.send("packet_tx"), receive_and_enable())
        await ctx.wait_checked("wire_tx")
        await check_events(ctx)

    return Scenario("enable_isolation", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx, "wire_rx": rx_wire},
                    expected={"wire_tx": (), "packet_rx": ()}, clock_periods=link_clocks(1000), seed=seed,
                    requirements=("REQ-CSR-02", "REQ-TX-04", "REQ-RX-04"))
