"""Check authored fixture scenarios and the generic scaffold."""
from __future__ import annotations
from scripts.run_ip_flow import FIXTURES

import ast

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import is_scenario_module, scenario_sources


@pytest.mark.parametrize("profile", ("single", "multi"))
def test_rtl_scenarios_define_real_case_builders(profile):
    """A scenario file defines data and test-case constructors, not only names."""
    folder = FIXTURES / profile / "dv/rtl/functional/scenarios"
    assert not is_scenario_module(folder / "common.py")
    sources = {path.stem: path for path in scenario_sources(folder)}
    for name in ("smoke", "backpressure", *(("frequency_tracking", "tx_loopback") if profile == "multi" else ("blind_acquisition", "impulse_response"))):
        case = ast.parse(sources[name].read_text())
        assert "build" in {node.name for node in case.body if isinstance(node, ast.FunctionDef)}
    assert is_scenario_module(folder / "smoke.py")


def test_recursive_scenario_catalogue_is_static_and_unique(tmp_path):
    """Nested factories retain stable IDs; helpers are not runnable cases."""
    root = tmp_path / 'scenarios'
    nested = root / 'protocol'
    nested.mkdir(parents=True)
    (root / '__init__.py').write_text('raise RuntimeError("must not import")\n')
    (nested / '__init__.py').write_text('raise RuntimeError("must not import")\n')
    (nested / 'smoke.py').write_text('raise RuntimeError("must not import")\ndef build(): pass\n')
    (nested / 'helper.py').write_text('def helper(): pass\n')
    assert scenario_sources(root) == (nested / 'smoke.py',)
    (root / 'smoke.py').write_text('def build(): pass\n')
    with pytest.raises(ValueError, match='duplicate RTL scenario ID smoke'):
        scenario_sources(root)
    (root / 'smoke.py').unlink()
    (nested / '__init__.py').unlink()
    with pytest.raises(ValueError, match='missing __init__.py'):
        scenario_sources(root)


def test_nested_scenario_factory_imports_relative_helpers(tmp_path):
    """The real loader resolves a nested package without altering the stable ID."""
    from flexsoc.tasks.dv.rtl.functional.tests import load_scenario
    root = tmp_path / 'dv/rtl/functional/scenarios'
    nested = root / 'protocol'
    nested.mkdir(parents=True)
    (root / '__init__.py').write_text('')
    (nested / '__init__.py').write_text('')
    (root / 'common.py').write_text('VALUE = 17\n')
    (nested / 'example.py').write_text('from ..common import VALUE\n'
        'from flexsoc.tasks.dv.rtl.functional.tests import Scenario\n'
        'async def sequence(ctx): pass\n'
        'def build(seed=1): return Scenario("example", sequence, seed=seed, model_config={"value": VALUE})\n')
    case = load_scenario(root, 'example', seed=7)
    assert case.name == 'example' and case.seed == 7 and case.model_config == {'value': 17}


@pytest.mark.parametrize("profile", ("single", "multi"))
def test_fixture_relative_imports_resolve_after_reorganization(profile):
    """Check every relative import in the actual authored scenario tree, including factories."""
    root = FIXTURES / profile / "dv/rtl/functional/scenarios"
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.level:
                continue
            package = path.parents[node.level - 1]
            assert package.is_relative_to(root), (path, node.lineno)
            if node.module:
                target = package.joinpath(*node.module.split("."))
                assert target.with_suffix(".py").is_file() or (target / "__init__.py").is_file(), (
                    path.relative_to(root), node.lineno, node.module)
