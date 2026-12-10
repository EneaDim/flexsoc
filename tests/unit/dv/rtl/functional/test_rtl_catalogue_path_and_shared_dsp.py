"""Regressions for RTL scenario ownership and the authored Multi DSP template."""

from __future__ import annotations
from scripts.run_ip_flow import FIXTURES

import shutil

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest, RTLTestsTask
from flexsoc.tasks.config.config import ConfigRequest, ConfigTask


@pytest.mark.parametrize("profile", ("single", "multi"))
def test_rtl_scenarios_do_not_import_model_scenarios(tmp_path, profile):
    """Discovery uses the RTL Python package and never the Model package."""
    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo"})).run()
    authored = run / "dv/rtl/functional/scenarios"
    authored.mkdir(parents=True)
    shutil.copytree(FIXTURES / profile / "dv/rtl/functional/scenarios", authored, dirs_exist_ok=True)
    (run / "dv/model").mkdir(parents=True)
    (run / "dv/model/scenarios.py").write_text("SCENARIOS = ('wrong_model_case',)\n")
    names = RTLTestsTask(RTLTestsRequest("list", run)).run().tests
    assert 'wrong_model_case' not in names and 'common' not in names
    assert 'smoke' in names
    if profile == 'multi':
        assert {'frequency_tracking', 'backpressure', 'tx_loopback'} <= set(names)


def test_single_equalizer_has_one_shared_multiplier():
    """Guard the folded arithmetic architecture rather than obsolete MAC modes."""
    folder = FIXTURES / "single/design/rtl/core"
    source = (folder / "dsp/equalizer/demo_equalizer_datapath.sv").read_text()
    controller = (folder / "dsp/equalizer/demo_equalizer_controller.sv").read_text()
    assert "assign product = mul_a * mul_b;" in source
    assert "gradient_q" in source and "power_q" in source
    assert "sample_valid_i && sample_ready_o" in controller
    assert "result_ready_i" in controller
