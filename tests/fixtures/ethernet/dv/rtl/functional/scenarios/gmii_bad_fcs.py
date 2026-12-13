"""Check invalid receive FCS and recovery across PHY reset."""
from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, StreamExpectation, Testbench
from .common import link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Declare the packet experiment and its independent expectations."""
    # 1. Prepare link settings, stimulus and independent packet expectations.
    speed = 1000
    length = 74
    padding = True
    ifg = 12
    # Deterministic independent byte-level stimulus and wire/RX oracle.
    body = bytes((index * 37 + 11) & 0xFF for index in range(length))
    tx, tx_wire, rx_wire, rx = packet_vectors(
        body, mii=False, padding=padding, bad_fcs=True, phy_error=False)
    wire_frames = (StreamExpectation(tx_wire, contiguous=True),)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        CSR = tb.regmap.PRIMARY
        # Observe effective configuration before sending any packet.
        await tb.drive("clk_i", phy_speed_i=2, phy_speed_valid_i=1)
        await tb.wait_cycles("tx_clk_o", 20)
        await tb.wait_cycles("rx_clk_o", 20)
        status = CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=1,
                            RX_ENABLED=1, CFG_PENDING=0)
        await tb.poll(CSR.STATUS.path, status, mask=CSR.STATUS.mask, timeout_cycles=1000)
        # TX: drive packet data and wait for the independently predicted wire frame.
        await tb.send("packet_tx", tx)
        await tb.wait_checked("wire_tx")
        # RX: supply the wire frame and check the decoded packet.
        await tb.send("wire_rx", rx_wire)
        await tb.wait_checked("packet_rx")
        # Allow event counters to cross domains before checking CSR readback.
        await tb.wait_cycles("rx_clk_o", 12)
        await tb.wait_cycles("clk_i", 12)
        await tb.check(CSR.TX_UNDERFLOW_COUNT.path, 0)
        await tb.check(CSR.RX_BAD_FRAME_COUNT.path, 1)
        await tb.check(CSR.RX_BAD_FCS_COUNT.path, 1)
        # At a quiescent boundary, exercise both mailbox reset epochs.
        # CSR storage survives PHY-only reset; event counters restart.
        await tb.write(CSR.INTR_STATE.path, CSR.INTR_STATE.mask)
        await tb.check(CSR.INTR_STATE.path, 0, mask=CSR.INTR_STATE.mask)
        for new_ifg in (20, 24):
            await tb.write(CSR.IFG.path, CSR.IFG(VALUE=new_ifg))
            await tb.wait_cycles("clk_i", 16)
            await tb.poll(CSR.STATUS.path, status, mask=CSR.STATUS.mask, timeout_cycles=1000)
            await tb.reset("phy_rst_i", cycles=8)
            await tb.poll(CSR.STATUS.path, status, mask=CSR.STATUS.mask, timeout_cycles=1000)
            await tb.check(CSR.CTRL.path, CSR.CTRL(TX_ENABLE=1, RX_ENABLE=1))
            await tb.check(CSR.IFG.path, new_ifg)
            await tb.check(CSR.TX_UNDERFLOW_COUNT.path, 0)
            await tb.check(CSR.RX_BAD_FRAME_COUNT.path, 0)
            await tb.check(CSR.RX_BAD_FCS_COUNT.path, 0)
            await tb.check(CSR.INTR_STATE.path, 0, mask=CSR.INTR_STATE.mask)

    # 3. Scenario contract: declare configuration and checks for the runner.
    # Ordered CONFIG accesses use raw contract values: CTRL enables TX/RX.
    # The runtime resolves the names through the generated CSR map.
    return Scenario(
        "gmii_bad_fcs", sequence,
        rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": int(padding)},
        model_config={"speed": speed, "length": length, "padding": padding,
                      "ifg": ifg, "bad_fcs": True, "phy_error": False},
        csr_config=(Register("write", "CTRL", 0b11), Register("expect", "CTRL", 0b11),
                    Register("write", "IFG", ifg), Register("expect", "IFG", ifg)),
        inputs={"packet_tx": tx * len(wire_frames), "wire_rx": rx_wire},
        expected={"wire_tx": wire_frames, "packet_rx": (StreamExpectation(rx),)},
        clock_periods=link_clocks(speed), seed=seed, timeout_us=1000,
    )
