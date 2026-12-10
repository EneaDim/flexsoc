"""Authored timer scenario."""
from .common import make

def build(seed=1):
    return make("timer", seed)
