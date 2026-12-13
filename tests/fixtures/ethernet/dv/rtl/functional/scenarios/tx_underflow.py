"""Verify TX starvation, error signaling, discarded tail and clean recovery."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed: int = 1) -> Scenario:
    """Build a deliberately interrupted frame and independent recovery vectors."""
    # 1. Prepare link settings, stimulus and independent packet expectations.
    body = bytes(range(16))
    prefix = tuple({"data": byte, "last": 0, "error": 0} for byte in body)
    tail = ({"data": 0xa5, "last": 1, "error": 0},)
    tx, wire, rx_wire, rx = packet_vectors(bytes(range(60)), False, padding=False)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        """Check meaningful abort semantics without specifying undefined abort bytes."""
        CSR = tb.regmap.PRIMARY
        await configure_link(tb, 1000)
        await tb.write(CSR.INTR_ENABLE.path, CSR.INTR_ENABLE(TX_UNDERFLOW=1, RX_BAD_FRAME=0, RX_BAD_FCS=0))
        observed = tb.subscribe("wire_tx")
        await tb.send("packet_tx", prefix)
        # The source deliberately drops valid without last. The MAC must flag underflow.
        await tb.poll(CSR.TX_UNDERFLOW_COUNT.path, 1, timeout_cycles=1000)
        await tb.send("packet_tx", tail)
        await tb.wait_event("phy_gmii_tx_clk_o", "phy_gmii_tx_en_o", 0)
        # At a legal IFG boundary all abort symbols must have been observed.
        await tb.wait_cycles("phy_gmii_tx_clk_o", 12)
        abort = []
        while not observed.empty():
            abort.append(observed.get_nowait())
        known = b"\x55" * 7 + b"\xd5" + body
        # No padding: the already accepted prefix must appear, followed by
        # at most one pipeline byte and four FCS/error symbols.
        tb.check_measurement("abort length", len(abort), minimum=len(known) + 1,
                              maximum=len(known) + 5)
        for index, byte in enumerate(known):
            tb.check_measurement(f"abort prefix byte {index}", abort[index]["data"],
                                  minimum=byte, maximum=byte)
            tb.check_measurement(f"abort prefix error {index}", abort[index]["error"], minimum=0, maximum=0)
        tb.check_measurement("abort terminal wire error", abort[-1]["error"], minimum=1, maximum=1)
        await check_events(tb, tx=1)
        await tb.check(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=1, RX_BAD_FRAME=0, RX_BAD_FCS=0),
                       mask=CSR.INTR_STATE.mask)
        await tb.check_signals("clk_i", intr_tx_underflow_o=1)
        await tb.write(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=1, RX_BAD_FRAME=0, RX_BAD_FCS=0))
        await tb.check(CSR.INTR_STATE.path, 0, mask=CSR.INTR_STATE.mask)
        await tb.parallel(tb.send("packet_tx", tx), tb.send("wire_rx", rx_wire))
        for index, expected in enumerate(wire):
            actual = await tb.receive(observed)
            for field, value in expected.items():
                tb.check_measurement(f"recovery wire {index}.{field}", actual[field], minimum=value, maximum=value)
        await tb.wait_checked("packet_rx")
        await tb.wait_cycles("phy_gmii_tx_clk_o", 12)
        await check_events(tb, tx=1)
        await tb.check_signals("clk_i", intr_tx_underflow_o=0)
        await tb.check_signals("phy_gmii_tx_clk_o", phy_gmii_tx_en_o=0)
        tb.check_measurement("extra wire symbols", observed.qsize(), minimum=0, maximum=0)

    # 3. Scenario contract: declare configuration and checks for the runner.
    # The abort payload/FCS after starvation is unspecified. The passive wire
    # subscriber checks its known prefix, error, bounded end and every recovery
    # symbol explicitly; the regular scoreboard checks the independent RX frame.
    return Scenario("tx_underflow", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 0},
                    inputs={"packet_tx": prefix + tail + tx, "wire_rx": rx_wire},
                    expected={"packet_rx": (StreamExpectation(rx),)},
                    ignored_outputs={"wire_tx": "Explicit abort and recovery checks via passive wire subscriber; invalid abort bytes are unspecified."},
                    clock_periods=link_clocks(1000), seed=seed,
                    requirements=("REQ-TX-04", "REQ-CSR-04", "REQ-CSR-06", "REQ-CDC-02"))
