"""Qualify the new DSP RTL using real full workflows, not test doubles."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import scenario_sources

REPOSITORY = TEST_REPOSITORY
SCRIPT = REPOSITORY / 'scripts/run_ip_flow.py'


@pytest.mark.e2e
@pytest.mark.parametrize('profile', ('single', 'multi'))
def test_dsp_reference_full_eda(tmp_path, profile):
    """Run three CSR transports, actual model tests, RTL simulation and coverage."""
    required_tools = ('fx', 'gcc', 'octave', 'slang', 'verilator', 'verilator_coverage', 'cocotb-config')
    required_modules = ('cocotb', 'cocotbext', 'hjson', 'mako', 'mistletoe')
    missing = [name for name in required_tools if not shutil.which(name)]
    missing += [name for name in required_modules if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip('real DSP EDA prerequisites missing: ' + ', '.join(missing))
    run = tmp_path / profile
    env = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / 'xdg'))
    result = subprocess.run([sys.executable, str(SCRIPT), '--flow', 'both', '--profile', profile,
                             '--run', str(run), '--period-ns', '10',
                             '--lint', '--cdc', '--rdc', '--dv', '--coverage'], cwd=REPOSITORY, env=env,
                            capture_output=True, text=True, timeout=7200)
    assert result.returncode == 0, (result.stdout, result.stderr)
    report = json.loads((run / 'dv/model/results/summary.json').read_text())
    assert 'Model languages: python, c, octave' in result.stdout
    assert report['status'] == 'PASS' and report['cases']['octave:cross_language'] == 'PASS'
    scenarios = {p.stem for p in scenario_sources(run / 'dv/rtl/functional/scenarios')}
    directed = {"latency", "invalid_commands"} if profile == "single" else {"invalid_configuration", "throughput"}
    assert directed <= scenarios
    for interface in ('reg_iface', 'tlul', 'axi_lite'):
        for name in scenarios:
            results = run / 'dv/rtl/functional/interfaces' / interface / 'results' / name
            record = json.loads((results / 'run.json').read_text())
            assert record['status'] == 'PASS' and record['checks_failed'] == 0
            assert record['checks_executed'] > 0 and record['inputs_applied'] > 0
            assert (results / 'wave.fst').stat().st_size > 0
            assert (results / 'coverage.dat').stat().st_size > 0
        measurement = "latency" if profile == "single" else "throughput"
        trace = (run / 'dv/rtl/functional/interfaces' / interface / 'results' / measurement / 'control.jsonl')
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        metrics = [item for item in events if item["op"] == "measurement"]
        assert metrics and all(item["minimum"] <= item["actual"] <= item["maximum"] for item in metrics)
        for stage in ("cdc", "rdc"):
            assert (run / "dv/rtl" / stage / interface / "summary.json").is_file()
        coverage = json.loads((run / 'dv/rtl/functional/coverage' / interface / 'summary.json').read_text())
        assert coverage['status'] == 'PASS' and set(coverage['scenarios']) == scenarios
