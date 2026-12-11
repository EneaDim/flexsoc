"""Parser and template tests; literal report snippets are test inputs, not native results."""
from pathlib import Path
import shutil
import subprocess

import pytest

from flexsoc.tasks.signoff.fusion import correlate
from flexsoc.tasks.signoff.gls import specialize_wrapper, vcd_scope
from flexsoc.tasks.signoff.power import power_values
from flexsoc.tasks.signoff.sta import context, timing_metrics
from flexsoc.templates.engine import templates


@pytest.mark.parametrize("stage,mode,status", (("post_syn", "setup", "FAIL"),
    ("post_syn", "hold", "REVIEW"), ("post_impl", "setup", "FAIL"), ("post_impl", "hold", "FAIL")))
def test_timing_violation(stage, mode, status):
    """Preserve the distinction between pre-layout hold and gating timing checks."""
    assert timing_metrics("wns -0.5\ntns -1.0\n", stage, mode)["status"] == status


def test_timing_unconstrained():
    """Zero WNS cannot hide an unconstrained endpoint or missing metrics."""
    text = "wns max 0.0\ntns max 0.0\nThere are 2 unconstrained endpoints.\n"
    assert timing_metrics(text, "post_impl", "setup")["status"] == "FAIL"
    with pytest.raises(ValueError, match="WNS/TNS"):
        timing_metrics("tns 0\n", "post_syn", "setup")


def test_power_annotation():
    """Require positive actual annotation, with no silent missing-metric defaults."""
    row = "Total 1e-4 2e-4 3e-4 6e-4\n"
    assert power_values(row)["total_w"] == 6e-4
    assert power_values(row + "annotated_percent=75.00%\n", activity=True)["annotated_percent"] == 75
    for text in (row, row + "annotated_percent=0%\n"):
        with pytest.raises(ValueError, match="annotate"):
            power_values(text, activity=True)


def test_fusion_exact_names():
    """Correlate only matched cell instances and retain unmatched identities."""
    timing = "Startpoint: a\nEndpoint: b\nPath Group: clk\nPath Type: max\n 0.2 0.1 0.3 ^ g0/Z (BUF_X1)\n 0.1 0.1 0.4 ^ g1/Z (BUF_X1)\n 0.4 data arrival time\n 0.1 slack (MET)\n"
    result = correlate(timing, "0.1 0.2 0.3 0.6 g0\n")
    assert result["paths"][0]["matched_instances"] == ["g0"]
    assert result["paths"][0]["unmatched_instances"] == ["g1"]
    with pytest.raises(ValueError, match="matches"):
        correlate(timing, "0.1 0.2 0.3 0.6 g9\n")


def test_gate_wrapper():
    """Remove DUT specialization only, preserving the native wrapper parameters."""
    text = "module demo_tb #(parameter N=1) ();\ndemo #( .N(N) ) u_dut (.clk(clk));\nendmodule\n"
    converted = specialize_wrapper(text, "demo")
    assert "demo_tb #(parameter N=1)" in converted
    assert "demo u_dut (.clk(clk))" in converted
    with pytest.raises(ValueError, match="instantiation"):
        specialize_wrapper("module other; endmodule", "demo")


def test_scope_requires_time(tmp_path):
    """Resolve the actual DUT hierarchy and reject an empty simulation trace."""
    path = tmp_path / "wave.vcd"
    header = "$scope module TOP $end\n$scope module demo_tb $end\n$scope module u_dut $end\n$upscope $end\n$upscope $end\n$upscope $end\n$enddefinitions $end\n"
    path.write_text(header + "#0\n#10\n")
    assert vcd_scope(path, "demo") == "TOP/demo_tb/u_dut"
    path.write_text(header + "#0\n")
    with pytest.raises(ValueError, match="timed DUT scope"):
        vcd_scope(path, "demo")


@pytest.mark.parametrize("stage", ("post_syn", "post_impl"))
def test_opensta_template_contract(stage, tmp_path):
    """Render every shared native Tcl body with strict template variables."""
    ctx = context(tmp_path, "demo", stage, Path("/tech/lib.lib"), Path("/run/top.v"), Path("/run/top.sdc"),
                  Path("/run/top.spef") if stage == "post_impl" else None, "typical", "setup")
    for name in ("sta", "power_estimate", "power_analysis", "fusion"):
        body = templates.render(f"signoff/opensta/{name}.tcl.j2", **ctx, activity_cmd="-input",
                                activity_model="primary_input_assumption", activity=0.1, duty=0.5)
        if name == "sta":
            body += "\n" + templates.render("signoff/opensta/sdf.tcl.j2", sdf_file="/run/top.sdf", divider="/")
        if name in ("power_analysis", "fusion"):
            body = templates.render("signoff/opensta/activity.tcl.j2", **ctx) + "\n" + body
        script = templates.render("signoff/opensta/common.tcl.j2", **ctx, final_block=body)
        assert "read_liberty" in script and "link_design" in script
        if shutil.which("tclsh"):
            # Tcl's parser checks completeness without executing any EDA commands.
            path = tmp_path / "check.tcl"
            path.write_text(script)
            result = subprocess.run(["tclsh"], input=f"set f [open {path} r]\nputs [info complete [read $f]]\nclose $f\n",
                                    text=True, capture_output=True, check=True)
            assert result.stdout.strip() == "1", result.stderr
