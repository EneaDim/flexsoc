"""Check coherent TX configuration updates while an actual frame is in flight."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Build one long frame and two closely queued post-update frames."""
    # 1. Prepare independent packet records for the state transitions under test.
    tx, wire, _, _ = packet_vectors(bytes(i % 256 for i in range(1024)), False)
    next_tx, next_wire, _, _ = packet_vectors(bytes(range(60)), False)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Observe pending during transmission and verify the applied IFG on later frames."""
        CSR = tb.regmap.PRIMARY
        await configure_link(tb, 1000)
        observed = tb.subscribe("wire_tx")
        first = tb.expect("wire_tx", wire, contiguous=True)

        async def updates():
            """Submit distinct legal requests while the MAC cannot acknowledge them."""
            await tb.receive(observed)
            await tb.write(CSR.IFG.path, CSR.IFG(VALUE=20))
            await tb.poll(CSR.STATUS.path, CSR.STATUS.field("CFG_PENDING").mask,
                      mask=CSR.STATUS.field("CFG_PENDING").mask, timeout_cycles=1000)
            await tb.write(CSR.IFG.path, CSR.IFG(VALUE=24))
            await tb.check(CSR.IFG.path, 24)
            await tb.check(CSR.STATUS.path,
                          CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=1,
                                     RX_ENABLED=1, CFG_PENDING=1), mask=CSR.STATUS.mask)
            await tb.check_signals("phy_gmii_tx_clk_o", phy_gmii_tx_en_o=1)

        await tb.parallel(tb.send("packet_tx", tx), updates())
        await tb.wait_checked(first)
        await tb.poll(CSR.STATUS.path,
                          CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=1,
                                     RX_ENABLED=1, CFG_PENDING=0), mask=CSR.STATUS.mask, timeout_cycles=1000)
        tb.expect("wire_tx", next_wire, contiguous=True)
        last = tb.expect("wire_tx", next_wire, min_idle_cycles=24, contiguous=True)
        await tb.send("packet_tx", next_tx + next_tx)
        await tb.wait_checked(last)
        await check_events(tb)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario("mailbox_update", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx + next_tx + next_tx},
                    expected={"wire_tx": (), "packet_rx": ()}, clock_periods=link_clocks(1000), seed=seed,
                    requirements=("REQ-CSR-03", "REQ-CSR-05", "REQ-TX-03", "REQ-CDC-01"))
