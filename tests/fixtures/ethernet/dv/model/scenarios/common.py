"""Authored Ethernet packet scenarios, independent of RTL and CSR transactions."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PacketScenario:
    """Describe a MAC frame stimulus and the intended receive outcome."""

    name: str
    requirement_ids: tuple[str, ...]
    speed_mbps: int
    body: bytes
    padding: bool = True
    ifg: int = 12
    bad_fcs: bool = False
    phy_error: bool = False


def frame_body(length: int) -> bytes:
    """Build an easily reproducible frame-body pattern."""
    return bytes((index * 37 + 11) & 255 for index in range(length))
