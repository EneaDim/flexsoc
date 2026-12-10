"""Authored Ethernet RTL scenario gmii_bad_fcs."""
from .common import build_packet


def build(seed=1):
    """Return the functional test plan; no simulation during validation."""
    return build_packet("gmii_bad_fcs", 1000, 74, bad_fcs=True, reset_recovery=True, seed=seed)
