"""Minimal signed transaction and snapshot."""
from .common import EqualizerConfig, build_case


def build(seed=1):
    """Return the authored scenario."""
    return build_case("smoke", (16384, -8192, 0, 1000), seed=seed)
