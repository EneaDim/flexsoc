"""Independent packet encoding and focused link/counter operations."""
from __future__ import annotations

import binascii
from flexsoc.tasks.dv.rtl.functional.tests import Testbench


# 1. Independent frame encoding: bytes and MII/GMII wire symbols.
def wire_symbols(frame: bytes, mii: bool) -> list[int]:
    """Convert octets to GMII bytes or low-nibble-first MII symbols."""
    if mii:
        return [n for octet in frame for n in (octet & 15, octet >> 4)]
    return list(frame)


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


# 2. Link timing: translate nominal Ethernet rate to physical and observed clocks.
def link_clocks(speed: int) -> dict[str, int]:
    """Return nominal physical and observed clock periods in picoseconds."""
    period = {1000: 8000, 100: 40000, 10: 400000}[speed]
    return {"phy_gtx_clk_i": 8000, "phy_gmii_rx_clk_i": period,
            "phy_mii_tx_clk_i": period if speed != 1000 else 40000,
            "tx_clk_o": period, "rx_clk_o": period, "phy_gmii_tx_clk_o": period}


# 3. Hardware setup: drive PHY status, write CSR intent and await acknowledgment.
async def configure_link(tb: Testbench, speed: int, *, tx_enable: int = 1,
                         rx_enable: int = 1) -> None:
    """Set synchronous PHY status and wait for effective mailbox completion."""
    CSR = tb.regmap.PRIMARY
    code = {10: 0, 100: 1, 1000: 2}[speed]
    await tb.drive("clk_i", phy_speed_i=code, phy_speed_valid_i=1)
    await tb.write(CSR.CTRL.path, CSR.CTRL(TX_ENABLE=tx_enable, RX_ENABLE=rx_enable))
    await tb.poll(CSR.STATUS.path, CSR.STATUS(SPEED=code, SPEED_VALID=1,
                  TX_ENABLED=tx_enable, RX_ENABLED=rx_enable, CFG_PENDING=0),
                  mask=CSR.STATUS.mask, timeout_cycles=1000)


# 4. Hardware checks: observe counter transfer and stable readback.
async def check_events(tb: Testbench, tx: int = 0, bad: int = 0, fcs: int = 0) -> None:
    """Wait for the independent event totals and reject unexpected increments."""
    CSR = tb.regmap.PRIMARY
    counters = ((CSR.TX_UNDERFLOW_COUNT, tx), (CSR.RX_BAD_FRAME_COUNT, bad),
                (CSR.RX_BAD_FCS_COUNT, fcs))
    for register, count in counters:
        await tb.poll(register.path, count, timeout_cycles=1000)
    # The registered Gray transfer uses two CSR stages and a CSR readback stage.
    await tb.wait_cycles("clk_i", 4)
    for register, count in counters:
        await tb.check(register.path, count)
