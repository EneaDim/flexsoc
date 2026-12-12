"""Exercise the real timing engine on mapped gates and explicit constraints."""
import shutil

import pytest

from flexsoc.tasks.core.pdk.views import Technology
from flexsoc.tasks.signoff.opensta import context
from flexsoc.tasks.signoff.sta.sta import run_timing


@pytest.mark.eda
@pytest.mark.parametrize("pdk", ("sky130", "ihp-sg13g2"))
def test_native_power_fusion(tmp_path, pdk):
    """Exercise the real OpenSTA activity and instance reports, then correlate without tools."""
    import json
    from flexsoc.tasks.signoff.fusion.fusion import correlate
    from flexsoc.tasks.signoff.power import instance_power
    from flexsoc.tasks.signoff.gls.gls import vcd_window
    from flexsoc.tasks.signoff.power_estimate.power_estimate import run_power_estimate
    from flexsoc.tasks.signoff.power_analysis.power_analysis import run_power_analysis

    if shutil.which("sta") is None:
        pytest.skip("pinned OpenSTA unavailable")
    tech = Technology.read(Technology.defaults(pdk))
    cell, inp, out = tech.spec.min_buffer
    netlist = tmp_path / "demo.v"
    netlist.write_text(f"module demo(input a, output y); {cell} u0 (.{inp}(a), .{out}(y)); endmodule\n")
    sdc = tmp_path / "demo.sdc"
    sdc.write_text("create_clock -name clk -period 10\n"
                   "set_input_delay -clock clk 1 [get_ports a]\n"
                   "set_output_delay -clock clk 1 [get_ports y]\n"
                   "set_input_transition 0.1 [get_ports a]\n")
    trace = tmp_path / "demo.vcd"
    trace.write_text("$timescale 1ns $end\n$scope module demo $end\n"
                     "$var wire 1 ! a $end\n$var wire 1 # y $end\n"
                     "$upscope $end\n$enddefinitions $end\n#0\n0!\n0#\n#5\n1!\n1#\n#10\n0!\n0#\n#20\n")
    timing_work = tmp_path / "sta"
    timing = run_timing(timing_work, context(timing_work, "demo", "post_syn", tech.liberty,
                                           netlist, sdc, None, "typical", "setup"))
    estimate_work = tmp_path / "estimate"
    estimate = run_power_estimate(estimate_work, context(estimate_work, "demo", "post_syn", tech.liberty,
                         netlist, sdc, None, "typical", "setup"), {"activity": 0.1, "duty": 0.5})
    assert estimate["total_w"] >= 0
    work = tmp_path / "power"
    values = context(work, "demo", "post_syn", tech.liberty, netlist, sdc, None, "typical", "setup")
    values.update(activity_file=str(trace), activity_scope="demo", workload="smoke", trace_window=vcd_window(trace))
    power = run_power_analysis(work, values)
    assert power["annotated_pins"] > 0 and power["total_w"] >= 0
    result = correlate(json.loads((timing_work / "setup_paths.json").read_text()),
                       instance_power((work / "instance_power.rpt").read_text()))
    assert timing["constraint_ok"] == 1 and result["unique_matched_instances"] == 1
