"""Exercise multiple RX events between observations in a slower CSR domain."""
import random

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed=1):
    """Build seeded good/FCS-error/PHY-error traffic and exact event totals."""
    rng = random.Random(seed)
    kinds = ("bad_fcs", "phy_error", "good") * 4
    frames = [packet_vectors(bytes(rng.randrange(256) for _ in range(60)), False,
                             bad_fcs=kind == "bad_fcs", phy_error=kind == "phy_error")
              for kind in kinds]
    wire = tuple(record for frame in frames for record in frame[2])
    expected = tuple(StreamExpectation(frame[3], contiguous=True) for frame in frames)

    async def sequence(ctx):
        """Drive line-rate bursts independently of the CSR observation cadence."""
        await configure_link(ctx, 1000)
        await ctx.write("", "INTR_ENABLE", 7)
        for frame in frames:
            await ctx.send("wire_rx", frame[2])
            # Minimum legal GMII inter-frame gap, not a CSR settling delay.
            await ctx.wait_cycles("phy_gmii_rx_clk_i", 12)
        await ctx.wait_checked("packet_rx")
        await check_events(ctx, bad=8, fcs=4)
        await ctx.check("", "INTR_STATE", 6, mask=7)
        await ctx.check_signals("clk_i", intr_tx_underflow_o=0,
                                intr_rx_bad_frame_o=1, intr_rx_bad_fcs_o=1)
        await ctx.write("", "INTR_STATE", 6)
        await ctx.check("", "INTR_STATE", 0, mask=7)
        await check_events(ctx, bad=8, fcs=4)
        await ctx.check_signals("clk_i", intr_rx_bad_frame_o=0, intr_rx_bad_fcs_o=0)

    # 2 us CSR period versus roughly 0.67 us between minimum GMII frames.
    # This exercises multiple source events per destination cycle in digital RTL.
    return Scenario("event_burst", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
                    inputs={"wire_rx": wire}, expected={"wire_tx": (), "packet_rx": expected},
                    clock_periods={**link_clocks(1000), "clk_i": 2_000_000}, seed=seed,
                    requirements=("REQ-CSR-04", "REQ-CSR-06", "REQ-CDC-02", "REQ-RX-04"))
