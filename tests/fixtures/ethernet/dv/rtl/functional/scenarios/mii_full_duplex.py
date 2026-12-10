"""Concurrent independent Ethernet traffic at 100 Mbps."""
from .common import full_duplex


def build(seed=1):
    """Build the native full-duplex scenario."""
    return full_duplex("mii_full_duplex", 100, seed)
