"""Independent packet vectors and native sequences for the actual MAC fixture."""
from __future__ import annotations

import binascii
from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, StreamExpectation


def wire_symbols(frame: bytes, mii: bool) -> list[int]:
    """Convert octets to GMII bytes or low-nibble-first MII symbols."""
    if mii:
        return [n for octet in frame for n in (octet & 15, octet >> 4)]
    return list(frame)


def build_packet(name: str, speed: int, length: int, *, padding: bool = True,
                 ifg: int = 12, bad_fcs: bool = False, phy_error: bool = False, reset_recovery: bool = False, seed=1) -> Scenario:
    """Compose independently predicted wire and RX packets and CSR checkpoints."""
    # Resolve structural PHY mode separately from functional packet controls.
    mii = speed != 1000
    period = {1000: 8000, 100: 40000, 10: 400000}[speed]
    speed_code = {10: 0, 100: 1, 1000: 2}[speed]
    # Independent byte-level expectation, including padding and FCS.
    body = bytes((index * 37 + 11) & 0xFF for index in range(length))
    tx, tx_wire, rx_wire, rx = packet_vectors(body, mii, padding=padding,
                                               bad_fcs=bad_fcs, phy_error=phy_error)
    # Frame continuity and IFG are protocol timing requirements, not pipeline latency.
    wire_frames = [StreamExpectation(tx_wire, contiguous=True)]
    if ifg != 12:
        wire_frames.append(StreamExpectation(tx_wire, min_idle_cycles=ifg * (2 if mii else 1), contiguous=True))

    async def sequence(ctx):
        """Configure the PHY speed, send frames, verify receive and event counters."""
        await ctx.drive("clk_i", phy_speed_i=speed_code, phy_speed_valid_i=1)
        await ctx.wait_cycles("tx_clk_o", 20)
        await ctx.wait_cycles("rx_clk_o", 20)
        await ctx.poll("", "STATUS", 0x1C | speed_code, mask=0x3F, timeout_cycles=1000)
        # Offer the second frame without waiting for the first wire output.
        await ctx.send("packet_tx", tx)
        if ifg != 12:
            await ctx.send("packet_tx", tx)
        await ctx.wait_checked("wire_tx")
        await ctx.send("wire_rx", rx_wire)
        await ctx.wait_checked("packet_rx")
        await ctx.wait_cycles("rx_clk_o", 12)
        await ctx.wait_cycles("clk_i", 12)
        await ctx.check("", "TX_UNDERFLOW_COUNT", 0)
        await ctx.check("", "RX_BAD_FRAME_COUNT", int(bad_fcs or phy_error))
        await ctx.check("", "RX_BAD_FCS_COUNT", int(bad_fcs))
        if reset_recovery:
            # At a quiescent boundary, exercise both mailbox reset epochs.
            # CSR storage must survive a PHY-only reset, while event counters
            # restart and no artificial interrupt is raised by the restart.
            await ctx.write("", "INTR_STATE", 7)
            await ctx.check("", "INTR_STATE", 0, mask=7)
            for new_ifg in (20, 24):
                await ctx.write("", "IFG", new_ifg)
                await ctx.wait_cycles("clk_i", 16)
                await ctx.poll("", "STATUS", 0x1C | speed_code, mask=0x3F, timeout_cycles=1000)
                await ctx.reset("phy_rst_i", cycles=8)
                await ctx.poll("", "STATUS", 0x1C | speed_code, mask=0x3F, timeout_cycles=1000)
                await ctx.check("", "CTRL", 3)
                await ctx.check("", "IFG", new_ifg)
                await ctx.check("", "TX_UNDERFLOW_COUNT", 0)
                await ctx.check("", "RX_BAD_FRAME_COUNT", 0)
                await ctx.check("", "RX_BAD_FCS_COUNT", 0)
                await ctx.check("", "INTR_STATE", 0, mask=7)


    return Scenario(name, sequence, rtl_parameters={"PHY_MII_MODE": int(mii), "TX_ENABLE_PADDING": int(padding)},
                    model_config={"speed": speed, "length": length, "padding": padding,
                                           "ifg": ifg, "bad_fcs": bad_fcs, "phy_error": phy_error},
                    csr_config=(Register("write", "CTRL", 3), Register("expect", "CTRL", 3),
                            Register("write", "IFG", ifg), Register("expect", "IFG", ifg)),
                    inputs={"packet_tx": tx * len(wire_frames), "wire_rx": rx_wire},
                    expected={"wire_tx": tuple(wire_frames), "packet_rx": (StreamExpectation(rx),)},
                    clock_periods={"phy_gtx_clk_i": 8000, "phy_gmii_rx_clk_i": period,
                                   "phy_mii_tx_clk_i": period if mii else 40000,
                                   "tx_clk_o": period, "rx_clk_o": period, "phy_gmii_tx_clk_o": period},
                    seed=seed, timeout_us=10000 if speed == 10 else 1000)


def packet_vectors(body: bytes, mii: bool, *, padding: bool = True,
                   bad_fcs: bool = False, phy_error: bool = False):
    """Predict independent TX/RX boundary records from a byte-level frame."""
    payload = body.ljust(max(60, len(body)), b"\x00") if padding else body
    frame = b"\x55" * 7 + b"\xd5" + payload + binascii.crc32(payload).to_bytes(4, "little")
    tx = tuple({"data": octet, "last": int(index == len(body) - 1), "error": 0}
               for index, octet in enumerate(body))
    tx_wire = tuple({"data": symbol, "error": 0} for symbol in wire_symbols(frame, mii))
    if bad_fcs:
        frame = frame[:-1] + bytes([frame[-1] ^ 1])
    symbols = wire_symbols(frame, mii)
    rx_wire = tuple({"data": symbol, "error": int(phy_error and index == len(symbols) - 1)}
                    for index, symbol in enumerate(symbols))
    rx = tuple({"data": octet, "last": int(index == len(payload) - 1),
                "error": int(index == len(payload) - 1 and (bad_fcs or phy_error))}
               for index, octet in enumerate(payload))
    return tx, tx_wire, rx_wire, rx


def link_clocks(speed: int) -> dict[str, int]:
    """Return nominal physical and observed clock periods in picoseconds."""
    period = {1000: 8000, 100: 40000, 10: 400000}[speed]
    return {"phy_gtx_clk_i": 8000, "phy_gmii_rx_clk_i": period,
            "phy_mii_tx_clk_i": period if speed != 1000 else 40000,
            "tx_clk_o": period, "rx_clk_o": period, "phy_gmii_tx_clk_o": period}


async def configure_link(ctx, speed: int, control: int = 3):
    """Set synchronous PHY status and wait for effective mailbox completion."""
    code = {10: 0, 100: 1, 1000: 2}[speed]
    await ctx.drive("clk_i", phy_speed_i=code, phy_speed_valid_i=1)
    await ctx.write("", "CTRL", control)
    await ctx.poll("", "STATUS", 4 | code | (control << 3), mask=0x3f,
                   timeout_cycles=1000)


async def check_events(ctx, tx: int = 0, bad: int = 0, fcs: int = 0):
    """Wait for the independent event totals and reject unexpected increments."""
    for register, count in (("TX_UNDERFLOW_COUNT", tx), ("RX_BAD_FRAME_COUNT", bad),
                            ("RX_BAD_FCS_COUNT", fcs)):
        await ctx.poll("", register, count, timeout_cycles=1000)
    # The registered Gray transfer uses two CSR stages and a CSR readback stage.
    await ctx.wait_cycles("clk_i", 4)
    for register, count in (("TX_UNDERFLOW_COUNT", tx), ("RX_BAD_FRAME_COUNT", bad),
                            ("RX_BAD_FCS_COUNT", fcs)):
        await ctx.check("", register, count)


def full_duplex(name: str, speed: int, seed: int) -> Scenario:
    """Check independent concurrent TX/RX frames and actual overlap on the wire."""
    import random
    rng = random.Random(seed)
    mii = speed != 1000
    tx, wire, _, _ = packet_vectors(bytes(rng.randrange(256) for _ in range(256)), mii)
    _, _, rx_wire, rx = packet_vectors(bytes(rng.randrange(256) for _ in range(192)), mii)

    async def sequence(ctx):
        """Start both sources together and observe RX while TX is still active."""
        await configure_link(ctx, speed)
        observed_rx = ctx.subscribe("packet_rx")

        async def overlap():
            """Require an actual RX transfer during the independently active TX frame."""
            await ctx.receive(observed_rx)
            await ctx.check_signals("phy_gmii_tx_clk_o", phy_gmii_tx_en_o=1)

        await ctx.parallel(ctx.send("packet_tx"), ctx.send("wire_rx"), overlap())
        await ctx.wait_checked("wire_tx")
        await ctx.wait_checked("packet_rx")
        await check_events(ctx)

    return Scenario(name, sequence, rtl_parameters={"PHY_MII_MODE": int(mii), "TX_ENABLE_PADDING": 1},
                    inputs={"packet_tx": tx, "wire_rx": rx_wire},
                    expected={"wire_tx": (StreamExpectation(wire, contiguous=True),),
                              "packet_rx": (StreamExpectation(rx),)},
                    clock_periods=link_clocks(speed), seed=seed,
                    requirements=("REQ-TX-01", "REQ-RX-01", "REQ-RX-04", "REQ-PHY-01", "REQ-CDC-04"))
