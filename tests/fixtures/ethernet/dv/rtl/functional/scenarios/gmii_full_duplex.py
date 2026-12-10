"""Concurrent independent Ethernet traffic at 1000 Mbps."""
from .common import full_duplex


def build(seed=1):
    """Build the native full-duplex scenario."""
    return full_duplex("gmii_full_duplex", 1000, seed)
