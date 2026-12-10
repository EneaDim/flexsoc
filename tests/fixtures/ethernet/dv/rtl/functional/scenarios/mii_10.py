"""Authored Ethernet RTL scenario mii_10."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("mii_10", 10, 100, seed=seed)
