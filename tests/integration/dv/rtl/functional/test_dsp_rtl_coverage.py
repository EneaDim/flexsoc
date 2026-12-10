"""Exercise Verilator code generation with coverage and no formal source set."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import shutil
import subprocess

import pytest


REPOSITORY = TEST_REPOSITORY
FIXTURES = REPOSITORY / 'tests/fixtures'
PRIMITIVES = REPOSITORY / 'hw/ips'


@pytest.mark.parametrize('profile,top', (
    ('single', 'demo_equalizer'),
    ('multi', 'demo_rx_frontend'),
    ('multi', 'demo_timing_recovery'),
))
def test_dsp_rtl_with_expression_coverage(tmp_path, profile, top):
    """Run actual C++ generation on the functional RTL closure only."""
    tool = shutil.which('verilator')
    if tool is None:
        pytest.skip('Verilator unavailable')
    core = FIXTURES / profile / 'design/rtl/core'
    sources = [PRIMITIVES / 'prim/sequential/fx_prim_ff.sv']
    if top == 'demo_rx_frontend':
        sources += [PRIMITIVES / 'prim_opentitan' / name for name in
                    ('prim_flop.sv', 'prim_flop_2sync.sv', 'prim_fifo_async.sv')]
        sources += sorted((core / 'frontend').glob('*.sv'))
    else:
        sources += [core / 'arithmetic/demo_fixed_pkg.sv']
        sources += sorted((core / 'dsp').rglob('*.sv'))
    # Use code generation, not --lint-only: V3Localize runs after elaboration.
    result = subprocess.run([tool, '--cc', '--sv', '--timing',
                             '--coverage-line', '--coverage-toggle', '--coverage-expr',
                             '--coverage-fsm', '--coverage-user', '-Wno-fatal',
                             '-I' + str(PRIMITIVES / 'pkgs'), '--top-module', top,
                             *map(str, sources)], cwd=tmp_path, capture_output=True,
                            text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / 'obj_dir' / f'V{top}.mk').is_file()
