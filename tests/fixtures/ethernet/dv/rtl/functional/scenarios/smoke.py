"""Basic MAC reset and CSR smoke workload."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from .reset_defaults import build as build_reset_defaults


def build(seed: int = 1) -> Scenario:
    """Reuse the independently authored reset checks under the smoke name."""
    scenario = build_reset_defaults(seed=seed)
    scenario.name = "smoke"
    return scenario
