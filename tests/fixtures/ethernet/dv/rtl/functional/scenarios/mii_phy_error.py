"""Authored Ethernet RTL scenario mii_phy_error."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("mii_phy_error", 100, 60, phy_error=True, seed=seed)
