"""Authored Ethernet RTL scenario gmii_long."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("gmii_long", 1000, 1514, seed=seed)
