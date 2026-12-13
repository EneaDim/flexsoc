"""Authored rx_fifo scenario."""
from .common import make

# Select the named case; common.py contains its DUT sequence and assertions.
def build(seed=1):
    return make("rx_fifo", seed)
