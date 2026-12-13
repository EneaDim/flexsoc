"""Exercise multiple RX events between observations in a slower CSR domain."""
import random

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Build seeded good/FCS-error/PHY-error traffic and exact event totals."""
    # 1. Prepare link settings, stimulus and independent packet expectations.
    rng = random.Random(seed)
    kinds = ("bad_fcs", "phy_error", "good") * 4
    frames = [packet_vectors(bytes(rng.randrange(256) for _ in range(60)), False,
                             bad_fcs=kind == "bad_fcs", phy_error=kind == "phy_error")
              for kind in kinds]
    wire = tuple(record for frame in frames for record in frame[2])
    expected = tuple(StreamExpectation(frame[3], contiguous=True) for frame in frames)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Drive line-rate bursts independently of the CSR observation cadence."""
        CSR = tb.regmap.PRIMARY
        await configure_link(tb, 1000)
        await tb.write(CSR.INTR_ENABLE.path, CSR.INTR_ENABLE(TX_UNDERFLOW=1, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        for frame in frames:
            await tb.send("wire_rx", frame[2])
            # Minimum legal GMII inter-frame gap, not a CSR settling delay.
            await tb.wait_cycles("phy_gmii_rx_clk_i", 12)
        await tb.wait_checked("packet_rx")
        await check_events(tb, bad=8, fcs=4)
        await tb.check(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=0, RX_BAD_FRAME=1, RX_BAD_FCS=1),
                       mask=CSR.INTR_STATE.mask)
        await tb.check_signals("clk_i", intr_tx_underflow_o=0,
                                intr_rx_bad_frame_o=1, intr_rx_bad_fcs_o=1)
        await tb.write(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=0, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.check(CSR.INTR_STATE.path, 0, mask=CSR.INTR_STATE.mask)
        await check_events(tb, bad=8, fcs=4)
        await tb.check_signals("clk_i", intr_rx_bad_frame_o=0, intr_rx_bad_fcs_o=0)

    # 3. Scenario contract: declare configuration and checks for the runner.
    # 2 us CSR period versus roughly 0.67 us between minimum GMII frames.
    # This exercises multiple source events per destination cycle in digital RTL.
    return Scenario("event_burst", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
                    inputs={"wire_rx": wire}, expected={"wire_tx": (), "packet_rx": expected},
                    clock_periods={**link_clocks(1000), "clk_i": 2_000_000}, seed=seed,
                    requirements=("REQ-CSR-04", "REQ-CSR-06", "REQ-CDC-02", "REQ-RX-04"))
