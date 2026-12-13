"""Exercise a PHY-only reset while a completed CSR write is still pending."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Use slow MII clocks to expose the pending handshake at the CSR boundary."""
    # 1. Prepare independent packet records for the state transitions under test.
    tx, wire, good_wire, good_rx = packet_vectors(bytes(range(60)), True)
    _, _, bad_wire, bad_rx = packet_vectors(bytes(range(60)), True, bad_fcs=True)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Verify pre-reset events, retained CSR state, replay and fresh traffic."""
        CSR = tb.regmap.PRIMARY
        await configure_link(tb, 10)
        bad = tb.expect("packet_rx", bad_rx)
        await tb.send("wire_rx", bad_wire)
        await tb.wait_checked(bad)
        await check_events(tb, bad=1, fcs=1)
        await tb.check(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=0, RX_BAD_FRAME=1, RX_BAD_FCS=1),
                       mask=CSR.INTR_STATE.mask)
        await tb.write(CSR.IFG.path, CSR.IFG(VALUE=24))
        await tb.poll(CSR.STATUS.path, CSR.STATUS.field("CFG_PENDING").mask,
                      mask=CSR.STATUS.field("CFG_PENDING").mask, timeout_cycles=1000)
        # No stream or bus transaction is active; the transport request is pending.
        await tb.reset("phy_rst_i", cycles=8)
        await tb.poll(CSR.STATUS.path,
                          CSR.STATUS(SPEED=0, SPEED_VALID=1, TX_ENABLED=1,
                                     RX_ENABLED=1, CFG_PENDING=0), mask=CSR.STATUS.mask, timeout_cycles=1000)
        await tb.check(CSR.CTRL.path, CSR.CTRL(TX_ENABLE=1, RX_ENABLE=1))
        await tb.check(CSR.IFG.path, 24)
        await check_events(tb)
        await tb.check(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=0, RX_BAD_FRAME=1, RX_BAD_FCS=1),
                       mask=CSR.INTR_STATE.mask)
        await tb.write(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=0, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.check(CSR.INTR_STATE.path, 0, mask=CSR.INTR_STATE.mask)
        tb.expect("wire_tx", wire, contiguous=True)
        last = tb.expect("wire_tx", wire, min_idle_cycles=48, contiguous=True)
        rx_ticket = tb.expect("packet_rx", good_rx)
        await tb.parallel(tb.send("packet_tx", tx + tx), tb.send("wire_rx", good_wire))
        await tb.wait_checked(last)
        await tb.wait_checked(rx_ticket)
        await check_events(tb)
        await tb.check(CSR.INTR_STATE.path, 0, mask=CSR.INTR_STATE.mask)

    # 3. Scenario contract: declare configuration and checks for the runner.
    return Scenario("reset_pending", sequence, rtl_parameters={"PHY_MII_MODE": 1, "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx + tx, "wire_rx": bad_wire + good_wire},
                    expected={"wire_tx": (), "packet_rx": ()}, clock_periods=link_clocks(10), seed=seed,
                    timeout_us=10000, requirements=("REQ-CSR-05", "REQ-CSR-06", "REQ-CDC-03", "REQ-TX-03"))
