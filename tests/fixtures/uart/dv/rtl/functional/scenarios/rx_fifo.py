"""Authored rx_fifo scenario."""
from .common import make

def build(seed=1):
    return make("rx_fifo", seed)
