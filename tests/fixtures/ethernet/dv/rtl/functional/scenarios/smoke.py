"""Basic MAC reset and CSR smoke workload."""
from .reset_defaults import build as build_reset_defaults


def build(seed=1):
    """Reuse the independently authored reset checks under the smoke name."""
    scenario = build_reset_defaults(seed=seed)
    scenario.name = "smoke"
    return scenario
