"""Exercise optional instance power with the actual OpenSTA Liberty model."""
import shutil

import pytest

from flexsoc.tasks.core.pdk.views import Technology
from flexsoc.tasks.signoff.opensta import context
from flexsoc.tasks.signoff.power import instance_power
from flexsoc.tasks.signoff.power_estimate.power_estimate import run_power_estimate


@pytest.mark.eda
def test_native_vectorless_instance_estimate(tmp_path):
    """Check real leaf names and power quantities, not a mocked native return code."""
    if shutil.which("sta") is None:
        pytest.skip("pinned OpenSTA unavailable")
    tech = Technology.read(Technology.defaults("sky130"))
    cell, inp, out = tech.spec.min_buffer
    netlist, sdc = tmp_path / "demo.v", tmp_path / "demo.sdc"
    netlist.write_text(f"module demo(input a, output y); {cell} u0 (.{inp}(a), .{out}(y)); endmodule\n")
    sdc.write_text("create_clock -name clk -period 20\nset_input_delay -clock clk 1 [get_ports a]\n"
                   "set_output_delay -clock clk 1 [get_ports y]\nset_input_transition 0.1 [get_ports a]\n")
    work = tmp_path / "estimate"
    result = run_power_estimate(work, context(work, "demo", "post_syn", tech.liberty, netlist, sdc, None,
                               "typical", "setup"), {"activity": .1, "duty": .5, "instance_power": True})
    rows = instance_power((work / "instance_power.rpt").read_text())
    assert "u0" in rows and result["instance_count"] >= 1 and result["total_w"] >= 0
