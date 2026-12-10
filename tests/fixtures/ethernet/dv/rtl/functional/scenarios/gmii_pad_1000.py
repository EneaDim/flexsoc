"""Authored Ethernet RTL scenario gmii_pad_1000."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("gmii_pad_1000", 1000, 42, seed=seed)
