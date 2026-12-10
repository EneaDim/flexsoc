"""Authored line_loopback scenario."""
from .common import make

def build(seed=1):
    return make("line_loopback", seed)
