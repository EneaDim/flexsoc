"""Autonomous serial-master startup with no CSR configuration."""
from .common import make

# Select the named case; common.py contains its DUT sequence and assertions.
def build(seed=1):
    return make("host_boot", seed)
