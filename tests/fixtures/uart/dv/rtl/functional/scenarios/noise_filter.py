"""Authored noise_filter scenario."""
from .common import make

def build(seed=1):
    return make("noise_filter", seed)
