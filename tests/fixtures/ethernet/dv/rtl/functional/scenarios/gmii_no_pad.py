"""Authored Ethernet RTL scenario gmii_no_pad."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("gmii_no_pad", 1000, 59, padding=False, seed=seed)
