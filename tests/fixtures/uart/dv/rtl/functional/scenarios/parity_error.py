"""Authored parity_error scenario."""
from .common import make

def build(seed=1):
    return make("parity_error", seed)
