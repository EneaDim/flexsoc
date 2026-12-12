"""Authored Python scenarios are loaded directly and preserve arbitrary lengths."""
from pathlib import Path
import pytest

from flexsoc.tasks.dv.rtl.functional.tests import load_scenario


def _authored(folder: Path, body: str):
    folder.mkdir()
    (folder / '__init__.py').write_text('')
    (folder / 'smoke.py').write_text(body)


def test_python_scenario_discovery_loads_large_authored_loop(tmp_path):
    root = tmp_path / 'scenarios'
    _authored(root, '''from flexsoc.tasks.dv.rtl.functional.tests import Scenario

async def sequence(ctx):
    raise AssertionError('must not execute at discovery')

def build(seed=1):
    return Scenario('smoke', sequence, seed=seed, inputs={'source': tuple({'data': i} for i in range(1000))})
''')
    case = load_scenario(root, 'smoke', seed=42)
    assert len(case.inputs['source']) == 1000
    assert case.inputs['source'][-1] == {'data': 999}
    assert case.seed == 42
    assert not any(root.glob('*.vec'))


def test_loader_rejects_unknown_and_unsafe_sources(tmp_path):
    root = tmp_path / 'scenarios'
    _authored(root, '''from flexsoc.tasks.dv.rtl.functional.tests import Scenario

def build():
    return Scenario('smoke')
''')
    with pytest.raises(ValueError, match='invalid RTL scenario name'):
        load_scenario(root, '../other')
    with pytest.raises(FileNotFoundError):
        load_scenario(root, 'other')
    (root / 'smoke.py').unlink()
    (root / 'smoke.py').symlink_to(tmp_path / 'absent.py')
    with pytest.raises((FileNotFoundError, ValueError)):
        load_scenario(root, 'smoke')


def test_standalone_scenario_does_not_import_unrelated_ancestor(tmp_path):
    """A noncanonical package must not inherit another project's import roots."""
    root = tmp_path / "unrelated/rtl/functional/scenarios"
    root.parent.mkdir(parents=True)
    for directory in (tmp_path / "design/model", tmp_path / "design/rtl/csr/py"):
        directory.mkdir(parents=True)
        (directory / "unrelated_flexsoc_source.py").write_text("VALUE = 42\n")
    _authored(root, '''from importlib.util import find_spec
from flexsoc.tasks.dv.rtl.functional.tests import Scenario

async def sequence(ctx):
    pass

def build():
    assert find_spec("unrelated_flexsoc_source") is None
    return Scenario("smoke", sequence)
''')
    assert load_scenario(root, "smoke").name == "smoke"
