"""Functional Ethernet frame and link-state model, independent of RTL buses."""
from __future__ import annotations
from dataclasses import dataclass, field

PREAMBLE = b'\x55' * 7 + b'\xd5'
FCS_POLY_REFLECTED = 0xEDB88320
DEFAULT_IFG = 12
MIN_FRAME_WITH_FCS = 64


def crc32_eth(data: bytes) -> int:
    """Calculate Ethernet CRC-32 independently of library implementations."""
    crc = 0xFFFFFFFF
    for octet in data:
        crc ^= octet
        for _ in range(8):
            crc = (crc >> 1) ^ (FCS_POLY_REFLECTED if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def fcs_octets(data: bytes) -> bytes:
    """Encode the Ethernet frame check sequence in wire byte order."""
    return crc32_eth(data).to_bytes(4, 'little')


def pad_frame(body: bytes, minimum_with_fcs: int = MIN_FRAME_WITH_FCS) -> bytes:
    """Pad a MAC frame body to the minimum length before appending FCS."""
    if minimum_with_fcs < 4:
        raise ValueError('minimum length must accommodate FCS')
    return body.ljust(max(len(body), minimum_with_fcs - 4), b'\x00')


@dataclass(frozen=True)
class TxFrame:
    wire: bytes       # From preamble through FCS; excludes idle symbols
    body: bytes       # After optional MAC padding, before FCS
    fcs: bytes
    ifg_octets: int   # Logical idle interval; not an assumed gmii_txd idle value


def encode_tx(body: bytes, *, padding: bool = True, ifg: int = DEFAULT_IFG) -> TxFrame:
    """Build a complete wire frame from an authored MAC frame body."""
    if not 12 <= ifg <= 255:
        raise ValueError('accepted oracle IFG must be between 12 and 255 octet times')
    transmitted = pad_frame(body) if padding else body
    crc = fcs_octets(transmitted)
    return TxFrame(PREAMBLE + transmitted + crc, transmitted, crc, ifg)


@dataclass(frozen=True)
class RxFrame:
    body: bytes
    valid_fcs: bool
    bad_frame: bool
    bad_fcs: bool
    phy_error: bool


def decode_rx(wire: bytes, *, phy_error: bool = False) -> RxFrame:
    """Parse a wire frame and report corruption or physical errors."""
    if not wire.startswith(PREAMBLE):
        raise ValueError('expected 7-octet preamble + SFD')
    if len(wire) < len(PREAMBLE) + 4:
        raise ValueError('truncated frame/FCS')
    body = wire[len(PREAMBLE):-4]
    good_crc = fcs_octets(body) == wire[-4:]
    return RxFrame(body, good_crc, not good_crc or phy_error, not good_crc, phy_error)


def corrupt_fcs(wire: bytes, bit: int = 0) -> bytes:
    """Corrupt one FCS bit to exercise receive error handling."""
    if len(wire) < len(PREAMBLE) + 4 or not 0 <= bit < 32:
        raise ValueError('invalid FCS corruption')
    buf = bytearray(wire)
    buf[-4 + bit // 8] ^= 1 << (bit % 8)
    return bytes(buf)


def mii_low_nibble_first(gmii_octets: bytes) -> tuple[int, ...]:
    """Split bytes into low-nibble-first MII symbols."""
    return tuple(nibble for x in gmii_octets for nibble in (x & 15, x >> 4))


def mii_to_gmii(nibbles: tuple[int, ...] | list[int]) -> bytes:
    """Recombine low-nibble-first MII symbols into bytes."""
    if len(nibbles) % 2 or any(n < 0 or n > 15 for n in nibbles):
        raise ValueError('MII requires an even count of 4-bit nibbles')
    return bytes(nibbles[i] | (nibbles[i + 1] << 4) for i in range(0, len(nibbles), 2))


SPEEDS = {10: (0, 'MII', 2_500_000), 100: (1, 'MII', 25_000_000), 1000: (2, 'GMII', 125_000_000)}


def speed_descriptor(mbps: int) -> tuple[int, str, int]:
    """Describe the nominal Ethernet speed and physical interface."""
    try:
        return SPEEDS[mbps]
    except KeyError as exc:
        raise ValueError(f'unsupported Ethernet speed: {mbps}') from exc


@dataclass
class ReferenceModel:
    """Model frame handling, link configuration and observable MAC events."""

    tx_enabled: bool = False
    rx_enabled: bool = False
    ifg: int = DEFAULT_IFG
    speed_mbps: int | None = None
    enabled_events: set[str] = field(default_factory=set)
    events: set[str] = field(default_factory=set)
    counters: dict[str, int] = field(default_factory=lambda: {
        "tx_underflow": 0, "rx_bad_frame": 0, "rx_bad_fcs": 0,
    })

    def configure(self, *, tx_enabled: bool | None = None,
                  rx_enabled: bool | None = None, ifg: int | None = None,
                  speed_mbps: int | None = None) -> None:
        """Apply functional configuration independently of register transactions."""
        if ifg is not None and not 12 <= ifg <= 255:
            raise ValueError("IFG must be between 12 and 255 octet times")
        if speed_mbps is not None:
            speed_descriptor(speed_mbps)
            self.speed_mbps = speed_mbps
        if tx_enabled is not None:
            self.tx_enabled = tx_enabled
        if rx_enabled is not None:
            self.rx_enabled = rx_enabled
        if ifg is not None:
            self.ifg = ifg

    def transmit(self, body: bytes, *, padding: bool = True) -> TxFrame:
        """Build a wire frame if functional transmission is enabled."""
        if not self.tx_enabled:
            raise ValueError("transmission is disabled")
        return encode_tx(body, padding=padding, ifg=self.ifg)

    def receive(self, wire: bytes, *, phy_error: bool = False) -> RxFrame:
        """Decode a wire frame and record observable reception errors."""
        if not self.rx_enabled:
            raise ValueError("reception is disabled")
        frame = decode_rx(wire, phy_error=phy_error)
        if frame.bad_frame:
            self.record_event("rx_bad_frame")
        if frame.bad_fcs:
            self.record_event("rx_bad_fcs")
        return frame

    def record_event(self, event: str) -> None:
        """Accumulate a functional event without assuming interrupt registers."""
        if event not in self.counters:
            raise ValueError(f"unknown event: {event}")
        self.counters[event] = (self.counters[event] + 1) & 0xFFFFFFFF
        self.events.add(event)

    def clear_events(self, *events: str) -> None:
        """Acknowledge the named observable events."""
        if not set(events).issubset(self.counters):
            raise ValueError("unknown event")
        self.events.difference_update(events)

    def reset(self) -> None:
        """Restore the functional model's initial state."""
        self.tx_enabled = False
        self.rx_enabled = False
        self.ifg = DEFAULT_IFG
        self.speed_mbps = None
        self.enabled_events.clear()
        self.events.clear()
        for event in self.counters:
            self.counters[event] = 0


TOP = "ethernet"
