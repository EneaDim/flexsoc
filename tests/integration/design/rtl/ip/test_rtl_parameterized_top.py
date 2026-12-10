"""Exercise the symbolic boundary with native Slang, not a synthetic AST."""
import shutil
import subprocess

import pytest

from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
from flexsoc.tasks.design.rtl.ip.ip import RTLRequest, RTLTask


def test_parameterized_top_without_prior_acceptance(tmp_path):
    """An overridden width must reach both top and authored core ports."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("native Slang is unavailable")
    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "widget", "csr_banks": {}})).run()
    core = run / "design/rtl/core/widget_core.sv"
    core.parent.mkdir(parents=True)
    core.write_text("""module widget_core #(parameter int unsigned DataWidth = 8) (
  input logic clk_i, rst_ni,
  input logic [DataWidth-1:0] a_i, b_i,
  output logic [DataWidth-1:0] q_o
);
  assign q_o = a_i ^ b_i;
endmodule
""")
    result = RTLTask(RTLRequest("top", run)).run()
    assert result.status == "GENERATED", result.diagnostics
    assert result.integrity == "MISSING"
    top = run / "design/rtl/interfaces/reg_iface/widget.sv"
    text = top.read_text()
    assert "DataWidth" in text and ".DataWidth(DataWidth)" in text
    for name in ("a_i", "b_i", "q_o"):
        assert any("DataWidth" in line and name in line for line in text.splitlines())
    subprocess.run([slang, "--top", "widget", "-GDataWidth=17", "-Werror",
                    str(core), str(top)], check=True, cwd=run)
