"""Authored host_ownership scenario."""
from .common import make

def build(seed=1):
    return make("host_ownership", seed)
