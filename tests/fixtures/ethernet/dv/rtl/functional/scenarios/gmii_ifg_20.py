"""Authored Ethernet RTL scenario gmii_ifg_20."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("gmii_ifg_20", 1000, 100, ifg=20, seed=seed)
