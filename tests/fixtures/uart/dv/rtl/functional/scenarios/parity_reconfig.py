"""Authored parity_reconfig scenario."""
from .common import make

def build(seed=1):
    return make("parity_reconfig", seed)
