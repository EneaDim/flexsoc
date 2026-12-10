"""Autonomous serial-master startup with no CSR configuration."""
from .common import make

def build(seed=1):
    return make("host_boot", seed)
