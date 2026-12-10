"""Exercise packed connectivity against an actual Slang AST, not a mock tool."""
import json
import shutil
import subprocess

import pytest

from flexsoc.tasks.dv.rtl.crossing.structural import load_design


@pytest.mark.eda
def test_real_packed_ast(tmp_path):
    """Elaborate a minimal RTL design and distinguish independent bus lanes."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source = tmp_path / "probe.sv"
    source.write_text("""module probe (
  input logic clk_a, clk_b, d_a, d_b,
  output logic same_q, cross_q
);
  logic a_q, b_q;
  logic [1:0] bus;
  always_ff @(posedge clk_a) a_q <= d_a;
  always_ff @(posedge clk_b) b_q <= d_b;
  assign bus = {a_q, b_q};
  always_ff @(posedge clk_a) begin
    same_q <= bus[1];
    cross_q <= bus[0];
  end
endmodule
""")
    ast = tmp_path / "ast.json"
    process = subprocess.run([slang, "--single-unit", "--top", "probe",
                              "--disable-instance-caching", "--ast-json", str(ast),
                              "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    design = load_design(json.loads(ast.read_text()), "probe")
    endpoints = {reg.name: key for key, reg in design.registers.items()}
    for destination, launch in (("same_q", "a_q"), ("cross_q", "b_q")):
        assert set(design.launch_bits(endpoints[f"probe.{destination}"])) == {endpoints[f"probe.{launch}"]}


@pytest.mark.eda
@pytest.mark.parametrize("tapped", (False, True))
def test_real_gray_pointer_candidate(tmp_path, tapped):
    """Elaborate reciprocal Gray paths and reject an actual exposed first stage."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks

    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source = tmp_path / "probe.sv"
    output = "ga1" if tapped else "ga2"
    source.write_text("""module probe (
  input logic clk_a, clk_b,
  output logic [3:0] seen_a, seen_b
);
  logic [3:0] ba, bb, ga, gb, ga1, ga2, gb1, gb2;
  always_ff @(posedge clk_a) begin
    ba <= ba + 4'd1;
    ga <= ba ^ (ba >> 1);
    gb1 <= gb;
    gb2 <= gb1;
  end
  always_ff @(posedge clk_b) begin
    bb <= bb + 4'd1;
    gb <= bb ^ (bb >> 1);
    ga1 <= ga;
    ga2 <= ga1;
  end
  assign seen_a = gb2;
  assign seen_b = """ + output + ";\nendmodule\n")
    ast = tmp_path / "ast.json"
    process = subprocess.run([slang, "--single-unit", "--top", "probe",
                              "--disable-instance-caching", "--ast-json", str(ast),
                              "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    design = load_design(json.loads(ast.read_text()), "probe")
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert len(checks["CDC-015"]["findings"]) == 2
    candidates = checks["CDC-016"]["findings"]
    assert len(candidates) == (0 if tapped else 1)
    if not tapped:
        assert candidates[0]["status"] == "REVIEW"
        assert candidates[0]["pointer_width"] == 4
