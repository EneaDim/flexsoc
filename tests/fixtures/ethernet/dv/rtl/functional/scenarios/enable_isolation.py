"""Check independent TX/RX enables at the packet boundaries, not only CSR readback."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Build disabled-RX, disabled-TX and re-enable transfers."""
    # 1. Prepare independent packet records for the state transitions under test.
    tx, wire, _, _ = packet_vectors(bytes(range(60)), False)
    _, _, rx_wire, rx = packet_vectors(bytes(range(60, 120)), False)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Require actual suppression and recovery of each independent datapath."""
        CSR = tb.regmap.PRIMARY
        await configure_link(tb, 1000, tx_enable=1, rx_enable=0)
        ticket = tb.expect("wire_tx", wire, contiguous=True)
        await tb.parallel(tb.send("packet_tx"), tb.send("wire_rx"))
        await tb.wait_checked(ticket)
        # RX must not produce any packet while disabled, including pipeline drain.
        await tb.wait_cycles("rx_clk_o", 12)
        await tb.write(CSR.CTRL.path, CSR.CTRL(TX_ENABLE=0, RX_ENABLE=1))
        await tb.poll(CSR.STATUS.path,
                          CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=0,
                                     RX_ENABLED=1, CFG_PENDING=0), mask=CSR.STATUS.mask, timeout_cycles=1000)
        rx_ticket = tb.expect("packet_rx", rx, contiguous=True)

        async def receive_and_enable():
            """Hold an offered TX frame stalled while the enabled RX receives a frame."""
            await tb.wait_cycles("tx_clk_o", 8)
            await tb.check_signals("tx_clk_o", tx_ready_o=0, phy_gmii_tx_en_o=0)
            await tb.send("wire_rx")
            await tb.wait_checked(rx_ticket)
            await tb.check_signals("tx_clk_o", tx_ready_o=0, phy_gmii_tx_en_o=0)
            tb.expect("wire_tx", wire, contiguous=True)
            await tb.write(CSR.CTRL.path, CSR.CTRL(TX_ENABLE=1, RX_ENABLE=1))
            await tb.poll(CSR.STATUS.path,
                          CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=1,
                                     RX_ENABLED=1, CFG_PENDING=0), mask=CSR.STATUS.mask, timeout_cycles=1000)

        # Native source holds valid, data, last and error until actual ready.
        await tb.parallel(tb.send("packet_tx"), receive_and_enable())
        await tb.wait_checked("wire_tx")
        await check_events(tb)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario("enable_isolation", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx, "wire_rx": rx_wire},
                    expected={"wire_tx": (), "packet_rx": ()}, clock_periods=link_clocks(1000), seed=seed,
                    requirements=("REQ-CSR-02", "REQ-TX-04", "REQ-RX-04"))
