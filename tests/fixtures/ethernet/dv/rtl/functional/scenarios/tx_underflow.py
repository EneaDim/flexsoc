"""Verify TX starvation, error signaling, discarded tail and clean recovery."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
from .common import check_events, configure_link, link_clocks, packet_vectors


def build(seed=1):
    """Build a deliberately interrupted frame and independent recovery vectors."""
    body = bytes(range(16))
    prefix = tuple({"data": byte, "last": 0, "error": 0} for byte in body)
    tail = ({"data": 0xa5, "last": 1, "error": 0},)
    tx, wire, rx_wire, rx = packet_vectors(bytes(range(60)), False, padding=False)

    async def sequence(ctx):
        """Check meaningful abort semantics without specifying undefined abort bytes."""
        await configure_link(ctx, 1000)
        await ctx.write("", "INTR_ENABLE", 1)
        observed = ctx.subscribe("wire_tx")
        await ctx.send("packet_tx", prefix)
        # The source deliberately drops valid without last. The MAC must flag underflow.
        await ctx.poll("", "TX_UNDERFLOW_COUNT", 1, timeout_cycles=1000)
        await ctx.send("packet_tx", tail)
        await ctx.wait_event("phy_gmii_tx_clk_o", "phy_gmii_tx_en_o", 0)
        # At a legal IFG boundary all abort symbols must have been observed.
        await ctx.wait_cycles("phy_gmii_tx_clk_o", 12)
        abort = []
        while not observed.empty():
            abort.append(observed.get_nowait())
        known = b"\x55" * 7 + b"\xd5" + body
        # No padding: the already accepted prefix must appear, followed by
        # at most one pipeline byte and four FCS/error symbols.
        ctx.check_measurement("abort length", len(abort), minimum=len(known) + 1,
                              maximum=len(known) + 5)
        for index, byte in enumerate(known):
            ctx.check_measurement(f"abort prefix byte {index}", abort[index]["data"],
                                  minimum=byte, maximum=byte)
            ctx.check_measurement(f"abort prefix error {index}", abort[index]["error"], minimum=0, maximum=0)
        ctx.check_measurement("abort terminal wire error", abort[-1]["error"], minimum=1, maximum=1)
        await check_events(ctx, tx=1)
        await ctx.check("", "INTR_STATE", 1, mask=7)
        await ctx.check_signals("clk_i", intr_tx_underflow_o=1)
        await ctx.write("", "INTR_STATE", 1)
        await ctx.check("", "INTR_STATE", 0, mask=7)
        await ctx.parallel(ctx.send("packet_tx", tx), ctx.send("wire_rx", rx_wire))
        for index, expected in enumerate(wire):
            actual = await ctx.receive(observed)
            for field, value in expected.items():
                ctx.check_measurement(f"recovery wire {index}.{field}", actual[field], minimum=value, maximum=value)
        await ctx.wait_checked("packet_rx")
        await ctx.wait_cycles("phy_gmii_tx_clk_o", 12)
        await check_events(ctx, tx=1)
        await ctx.check_signals("clk_i", intr_tx_underflow_o=0)
        await ctx.check_signals("phy_gmii_tx_clk_o", phy_gmii_tx_en_o=0)
        ctx.check_measurement("extra wire symbols", observed.qsize(), minimum=0, maximum=0)

    # The abort payload/FCS after starvation is unspecified. The passive wire
    # subscriber checks its known prefix, error, bounded end and every recovery
    # symbol explicitly; the regular scoreboard checks the independent RX frame.
    return Scenario("tx_underflow", sequence, rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": 0},
                    inputs={"packet_tx": prefix + tail + tx, "wire_rx": rx_wire},
                    expected={"packet_rx": (StreamExpectation(rx),)},
                    ignored_outputs={"wire_tx": "Explicit abort and recovery checks via passive wire subscriber; invalid abort bytes are unspecified."},
                    clock_periods=link_clocks(1000), seed=seed,
                    requirements=("REQ-TX-04", "REQ-CSR-04", "REQ-CSR-06", "REQ-CDC-02"))
