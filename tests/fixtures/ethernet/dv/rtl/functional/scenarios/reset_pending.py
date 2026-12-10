"""Exercise a PHY-only reset while a completed CSR write is still pending."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed=1):
    """Use slow MII clocks to expose the pending handshake at the CSR boundary."""
    tx, wire, good_wire, good_rx = packet_vectors(bytes(range(60)), True)
    _, _, bad_wire, bad_rx = packet_vectors(bytes(range(60)), True, bad_fcs=True)

    async def sequence(ctx):
        """Verify pre-reset events, retained CSR state, replay and fresh traffic."""
        await configure_link(ctx, 10)
        bad = ctx.expect("packet_rx", bad_rx)
        await ctx.send("wire_rx", bad_wire)
        await ctx.wait_checked(bad)
        await check_events(ctx, bad=1, fcs=1)
        await ctx.check("", "INTR_STATE", 6, mask=7)
        await ctx.write("", "IFG", 24)
        await ctx.poll("", "STATUS", 0x20, mask=0x20, timeout_cycles=1000)
        # No stream or bus transaction is active; the transport request is pending.
        await ctx.reset("phy_rst_i", cycles=8)
        await ctx.poll("", "STATUS", 0x1c, mask=0x3f, timeout_cycles=1000)
        await ctx.check("", "CTRL", 3)
        await ctx.check("", "IFG", 24)
        await check_events(ctx)
        await ctx.check("", "INTR_STATE", 6, mask=7)
        await ctx.write("", "INTR_STATE", 6)
        await ctx.check("", "INTR_STATE", 0, mask=7)
        ctx.expect("wire_tx", wire, contiguous=True)
        last = ctx.expect("wire_tx", wire, min_idle_cycles=48, contiguous=True)
        rx_ticket = ctx.expect("packet_rx", good_rx)
        await ctx.parallel(ctx.send("packet_tx", tx + tx), ctx.send("wire_rx", good_wire))
        await ctx.wait_checked(last)
        await ctx.wait_checked(rx_ticket)
        await check_events(ctx)
        await ctx.check("", "INTR_STATE", 0, mask=7)

    return Scenario("reset_pending", sequence, rtl_parameters={"PHY_MII_MODE": 1, "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx + tx, "wire_rx": bad_wire + good_wire},
                    expected={"wire_tx": (), "packet_rx": ()}, clock_periods=link_clocks(10), seed=seed,
                    timeout_us=10000, requirements=("REQ-CSR-05", "REQ-CSR-06", "REQ-CDC-03", "REQ-TX-03"))
