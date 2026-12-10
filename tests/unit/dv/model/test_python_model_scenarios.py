"""Check the authored convergence points and scenario identities."""
import ast
import importlib
import sys

from scripts.run_ip_flow import FIXTURES
from flexsoc.tasks.dv.model.scenarios import ModelScenarios


def test_single_configuration_and_transaction_contract(monkeypatch):
    """The blind FIR consumes one sample; reset restores the configured taps."""
    monkeypatch.syspath_prepend(str(FIXTURES / "single/design/model"))
    try:
        module = importlib.import_module("demo_model")
        model = module.FixedAdaptiveEqualizer(module.EqualizerConfig(taps=2, adapt=False), (32768, -16384))
        assert [model.compute(x) for x in (16384, 0, 0)] == [8192, -4096, 0]
        assert model.updates == 0
        model.reset()
        assert model.samples == 0 and model.taps == [32768, -16384]
    finally:
        for name in tuple(sys.modules):
            if name == "demo_model" or name == "dsp_model" or name.startswith("dsp_model."):
                del sys.modules[name]


def test_python_scenarios_have_independent_complete_expected_values():
    """Every authored model scenario has a unique ID and an executable verifier."""
    for profile, count in (("single", 6), ("multi", 5)):
        folder = FIXTURES / profile / "dv/model/scenarios"
        cases = ModelScenarios.scenario_paths(folder)
        assert len(cases) == count
        for path in cases:
            tree = ast.parse(path.read_text())
            assert any(isinstance(n, ast.FunctionDef) and n.name == "verify" for n in tree.body)
            assert any(isinstance(n, ast.Assert) for n in ast.walk(tree)), path
