"""Exercise the DSP reference fixtures with real public producers.

L1 and source acceptance do not imply RTL elaboration or simulation success.
"""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from scripts.run_ip_flow import FIXTURES, IPFlowRunner
from flexsoc.tasks.dv.rtl.functional.tests import scenario_sources

REPOSITORY = TEST_REPOSITORY
SCRIPT = REPOSITORY / 'scripts/run_ip_flow.py'
PROFILES = ('single', 'multi')


@pytest.mark.parametrize('profile,case_count', (('single', 8), ('multi', 7)))
def test_dsp_reference_l1_package(tmp_path, profile, case_count):
    """Qualify and reload Python/C references through real model test runners."""
    if not shutil.which('gcc'):
        pytest.skip('GCC unavailable')
    run = tmp_path / profile
    env = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / 'xdg'))
    result = subprocess.run([sys.executable, str(SCRIPT), '--flow', 'l1', '--profile', profile,
                             '--languages', 'python', 'c', '--run', str(run)],
                            cwd=REPOSITORY, env=env, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, (result.stdout, result.stderr)
    report = json.loads((run / 'dv/model/results/summary.json').read_text())
    assert report['status'] == 'PASS' and len(report['cases']) == case_count
    assert set(report['cases'].values()) == {'PASS'}
    assert report['cases']['python:cross_language'] == report['cases']['c:cross_language'] == 'PASS'
    for workspace in (run, run.with_name(profile + '_l1_reloaded')):
        qualification = json.loads((workspace / '.fx/qualification/L1/qualification.json').read_text())
        assert qualification['status'] == 'QUALIFIED'
        assert (workspace / 'design/model/dsp_model/arithmetic/fixed.py').is_file()
        assert (workspace / 'design/model/c/arithmetic/fixed.c').is_file()
        assert (workspace / 'dv/model/known_vectors.csv').is_file()


@pytest.mark.parametrize('profile', PROFILES)
def test_dsp_reference_source_acceptance(tmp_path, monkeypatch, profile):
    """Exercise setup/edit/validate, without substituting a fake EDA producer."""
    pytest.importorskip("hjson")
    monkeypatch.chdir(REPOSITORY)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    run = tmp_path / profile
    runner = IPFlowRunner()
    runner.configure(run, profile)
    for section, stage in (('design/rtl/csr', 'csr'), ('design/rtl/core', 'rtl')):
        runner.author_fixture(run, profile, section, stage)
        subprocess.run(['fx', stage, '--validate', '--ws', str(run), '--isolated'], check=True)
        originals = sorted((FIXTURES / profile / section).rglob('*.hjson' if stage == 'csr' else '*.sv'))
        assert originals
        for original in originals:
            assert (run / section / original.relative_to(FIXTURES / profile / section)).read_bytes() == original.read_bytes()


@pytest.mark.parametrize('profile', PROFILES)
def test_dsp_command_register_contract(profile):
    """Commands must be write-through strobes, not delayed stored state."""
    maps = sorted((FIXTURES / profile / 'design/rtl/csr').glob('*.hjson'))
    assert len(maps) == (1 if profile == 'single' else 2)
    for path in maps:
        command = next(reg for reg in json.loads(path.read_text())['registers']
                       if reg['name'] == 'COMMAND')
        assert command['swaccess'] == 'wo'
        assert command['hwaccess'] == 'hro'
        assert command['hwext'] == command['hwqe'] == 'true'


@pytest.mark.parametrize('profile', PROFILES)
def test_dsp_reference_real_reggen_scenario_factories(tmp_path, monkeypatch, profile):
    """Use actual generated Python CSR maps to build and validate every scenario."""
    missing = [name for name in ('hjson', 'mako', 'mistletoe') if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip('RegGen prerequisites unavailable: ' + ', '.join(missing))
    monkeypatch.chdir(REPOSITORY)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    run = tmp_path / profile
    runner = IPFlowRunner()
    runner.configure(run, profile)
    for section, stage in (('design/model', 'model'), ('design/rtl/csr', 'csr'),
                           ('dv/rtl/functional', 'rtest')):
        runner.author_fixture(run, profile, section, stage)
        if stage != 'rtest':
            subprocess.run(['fx', stage, '--validate', '--ws', str(run), '--isolated'], check=True)
    subprocess.run(['fx', 'csr', '--rtl', '--ws', str(run), '--isolated'], check=True)
    # Verify the actual generated implementation, not just HJSON metadata.
    cores = sorted((run / 'design/rtl/csr/rtl').glob('*_reg_core.sv'))
    assert len(cores) == (1 if profile == 'single' else 2)
    for path in cores:
        text = path.read_text()
        instances = re.findall(r'prim_subreg_ext\s*#\s*\([^;]*?\)\s+u_(command\w*)\s*\(', text)
        expected = {'command'} if path.name == 'demo_adc_reg_core.sv' else {'command_commit', 'command_snapshot'}
        assert set(instances) == expected, (path, instances)
        assert re.search(r'assign\s+command_qe\s*=', text), path
        assert not re.search(r'\bu_command\w*_qe\s*\(', text), path
    subprocess.run(['fx', 'csr', '--py', '--ws', str(run), '--isolated'], check=True)
    runner.author_fixture(run, profile, 'dv/model', 'mtest')
    subprocess.run(['fx', 'mtest', '--run', '--ws', str(run), '--isolated'], check=True)
    subprocess.run(['fx', 'rtest', '--setup', '--ws', str(run), '--isolated'], check=True)
    subprocess.run(['fx', 'rtest', '--validate', '--ws', str(run), '--isolated'], check=True)
    names = {path.stem for path in scenario_sources(run / 'dv/rtl/functional/scenarios')}
    assert {'smoke', 'backpressure'} <= names
