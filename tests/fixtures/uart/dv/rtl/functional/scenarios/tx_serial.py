"""Authored tx_serial scenario."""
from .common import make

def build(seed=1):
    return make("tx_serial", seed)
