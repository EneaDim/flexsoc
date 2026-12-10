"""Authored host_read scenario."""
from .common import make

def build(seed=1):
    return make("host_read", seed)
