"""Pytest convergence point for the authored hierarchical scenario package."""
import importlib
from pathlib import Path

import pytest


def discover():
    """Import authored scenario modules; support packages without test markers."""
    root = Path(__file__).parent
    modules = {}
    for path in sorted((root / "scenarios").rglob("*.py")):
        if path.name.startswith("_"):
            continue
        module = importlib.import_module(".".join(path.relative_to(root).with_suffix("").parts))
        identity = getattr(module, "SCENARIO", None)
        if identity is None:
            continue
        if identity != path.stem or identity in modules:
            raise ValueError(f"Invalid or duplicate scenario ID: {identity}")
        modules[identity] = module
    return modules


SCENARIOS = discover()


@pytest.mark.parametrize("name", SCENARIOS)
def test_model_case(name):
    """Execute the independent authored numerical verifier."""
    SCENARIOS[name].verify()
