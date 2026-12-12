"""Exercise the real timing engine on mapped gates and explicit constraints."""
import shutil

import pytest

from flexsoc.tasks.core.pdk.views import Technology
from flexsoc.tasks.signoff.opensta import context
from flexsoc.tasks.signoff.sta.sta import run_timing


@pytest.mark.eda
@pytest.mark.parametrize("pdk", ("sky130", "ihp-sg13g2"))
@pytest.mark.parametrize("violated", (False, True))
def test_native_sta_qor(tmp_path, pdk, violated):
    """Report met and violated paths with real Liberty and two clock groups."""
    if shutil.which("sta") is None:
        pytest.skip("pinned OpenSTA unavailable")
    tech = Technology.read(Technology.defaults(pdk))
    cell, inp, out = tech.spec.min_buffer
    netlist = tmp_path / "demo.v"
    netlist.write_text(f"module demo(input a, b, output y, z);\n"
                       f"{cell} u0 (.{inp}(a), .{out}(y));\n"
                       f"{cell} u1 (.{inp}(b), .{out}(z));\nendmodule\n")
    sdc = tmp_path / "demo.sdc"
    sdc.write_text("create_clock -name clk_a -period 100\n"
                   "create_clock -name clk_b -period 120\n"
                   "set_clock_groups -asynchronous -group [get_clocks clk_a] -group [get_clocks clk_b]\n"
                   "set_input_delay -clock clk_a -max 1 [get_ports a]\n"
                   "set_input_delay -clock clk_a -min 0 [get_ports a]\n"
                   "set_input_delay -clock clk_b -max 1 [get_ports b]\n"
                   "set_input_delay -clock clk_b -min 0 [get_ports b]\n"
                   f"set_output_delay -clock clk_a -max {110 if violated else 1} [get_ports y]\n"
                   "set_output_delay -clock clk_a -min 0 [get_ports y]\n"
                   "set_output_delay -clock clk_b -max 1 [get_ports z]\n"
                   "set_output_delay -clock clk_b -min 0 [get_ports z]\n"
                   "set_input_transition 0.1 [get_ports {a b}]\n")
    work = tmp_path / "typical"
    values = context(work, "demo", "post_syn", tech.liberty, netlist, sdc, None, "typical", "setup")
    result = run_timing(work, values)
    setup = result["modes"]["setup"]
    assert result["clock_count"] == 2 and result["constraint_ok"] == 1
    assert setup["reported_paths"] >= 2 and setup["violating_endpoints"] == int(violated)
    assert (setup["worst_slack_ns"] < 0) == violated
    assert setup["status"] == ("FAIL" if violated else "PASS")
    assert result["modes"]["hold"]["role"] == "advisory"
    assert (work / "sta.tcl").is_file() and (work / "qor.json").is_file()
