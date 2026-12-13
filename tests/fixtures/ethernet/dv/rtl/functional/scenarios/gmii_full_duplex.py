"""Concurrent independent Ethernet traffic at 1000 Mbit/s."""
import random

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Check independent concurrent TX/RX frames and actual overlap on the wire."""
    # 1. Prepare link settings, stimulus and independent packet expectations.
    speed = 1000
    rng = random.Random(seed)
    tx, wire, _, _ = packet_vectors(bytes(rng.randrange(256) for _ in range(256)), False)
    _, _, rx_wire, rx = packet_vectors(bytes(rng.randrange(256) for _ in range(192)), False)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        await configure_link(tb, speed)
        observed_rx = tb.subscribe("packet_rx")

        async def overlap():
            """Require an actual RX transfer during the independently active TX frame."""
            await tb.receive(observed_rx)
            await tb.check_signals("phy_gmii_tx_clk_o", phy_gmii_tx_en_o=1)

        await tb.parallel(tb.send("packet_tx"), tb.send("wire_rx"), overlap())
        await tb.wait_checked("wire_tx")
        await tb.wait_checked("packet_rx")
        await check_events(tb)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario(
        "gmii_full_duplex", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
        inputs={"packet_tx": tx, "wire_rx": rx_wire},
        expected={"wire_tx": (StreamExpectation(wire, contiguous=True),),
                  "packet_rx": (StreamExpectation(rx),)},
        clock_periods=link_clocks(speed), seed=seed,
        requirements=("REQ-TX-01", "REQ-RX-01", "REQ-RX-04", "REQ-PHY-01", "REQ-CDC-04"),
    )
