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
