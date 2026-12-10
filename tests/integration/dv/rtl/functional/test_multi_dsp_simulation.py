"""Direct timed simulation of the complex timing core, independent of CSR/CDC."""
from scripts.run_ip_flow import FIXTURES

import shutil
import subprocess

import pytest


@pytest.mark.integration
def test_multi_timing_core_signed_interpolation_and_stalled_output(tmp_path):
    """Check fractional known answers and the elastic stage in actual RTL."""
    tool = shutil.which("verilator")
    if tool is None or shutil.which("make") is None or shutil.which("g++") is None:
        pytest.skip("Verilator --binary simulation prerequisites unavailable")
    core = FIXTURES / "multi/design/rtl/core"
    package = core / "arithmetic/demo_fixed_pkg.sv"
    sources = sorted((core / "dsp").rglob("*.sv"))
    tb = tmp_path / "tb.sv"
    tb.write_text(r'''
module tb;
  timeunit 1ns;
  timeprecision 1ps;
  logic clk_i = 1'b0;
  always #5 clk_i = ~clk_i;
  logic rst_ni = 1'b0;
  logic commit_i = 1'b0;
  logic configured_i = 1'b0;
  logic [31:0] phase_i = 32'd524288;
  int observed = 0;
  logic signed [15:0] i_i = '0, q_i = '0;
  logic valid_i = 1'b0;
  logic ready_i = 1'b0;
  logic ready_o, valid_o;
  logic signed [15:0] i_o, q_o;
  logic [31:0] symbols_o;
  logic signed [63:0] error_o, integral_o, position_o;

  demo_timing_recovery dut (
    .clk_i,
    .rst_ni,
    .commit_i,
    .configured_i,
    .fault_i(1'b0),
    .enable_i(1'b0),
    .kp_shift_i(5'd2),
    .ki_shift_i(5'd9),
    .phase_i,
    .frequency_i(32'd0),
    .integral_limit_i(32'd41943),
    .step_limit_i(32'd209715),
    .i_i,
    .q_i,
    .valid_i,
    .ready_o,
    .i_o,
    .q_o,
    .valid_o,
    .ready_i,
    .symbols_o,
    .error_o,
    .integral_o,
    .position_o
  );

  task automatic send(input logic signed [15:0] iv, qv);
    @(negedge clk_i);
    i_i = iv;
    q_i = qv;
    valid_i = 1'b1;
    if (!ready_o) $fatal(1, "unexpected input stall");
    @(posedge clk_i);
    @(negedge clk_i);
    valid_i = 1'b0;
  endtask

  initial begin
    repeat (3) @(negedge clk_i);
    rst_ni = 1'b1;
    commit_i = 1'b1;
    @(negedge clk_i);
    commit_i = 1'b0;
    configured_i = 1'b1;
    send(-16'sd1000, 16'sd3000);
    if (valid_o) $fatal(1, "left endpoint cannot produce a symbol");
    send(16'sd1000, -16'sd1000);
    // At 0.5 samples, I=0 and Q=1000. Hold valid while the sink stalls.
    if (!valid_o || i_o != 0 || q_o != 1000 || ready_o)
      $fatal(1, "fractional output incorrect");
    repeat (4) begin
      @(negedge clk_i);
      if (!valid_o || i_o != 0 || q_o != 1000 || ready_o || symbols_o != 1)
        $fatal(1, "stalled symbol changed");
    end
    ready_i = 1'b1;
    @(negedge clk_i);
    if (valid_o) $fatal(1, "output did not retire");
    send(16'sd2000, -16'sd2000);
    send(16'sd3000, -16'sd3000);
    send(16'sd4000, -16'sd4000);
    // Next symbol at 4.5: half-way between samples 4 and 5.
    @(negedge clk_i);
    ready_i = 1'b0;
    send(16'sd5000, -16'sd5000);
    if (!valid_o || i_o != 4500 || q_o != -4500 || symbols_o != 2)
      $fatal(1, "second symbol incorrect");
    if (position_o != 64'sd4718592 || integral_o != 0)
      $fatal(1, "open-loop position or integral incorrect");
    // New coordinated epoch: drive one input on every cycle, not one
    // transaction every two cycles as in the directed fractional case.
    @(negedge clk_i);
    rst_ni = 1'b0;
    configured_i = 1'b0;
    valid_i = 1'b0;
    ready_i = 1'b1;
    repeat (3) @(negedge clk_i);
    rst_ni = 1'b1;
    phase_i = 0;
    commit_i = 1'b1;
    @(negedge clk_i);
    commit_i = 1'b0;
    configured_i = 1'b1;
    for (int k = 0; k < 16; k++) begin
      @(negedge clk_i);
      valid_i = 1'b1;
      i_i = 16'(k*100);
      q_i = -16'(k*100);
      #1;
      if (!ready_o) $fatal(1, "full-rate sample %0d stalled", k);
      if (valid_o) begin
        if (i_o != 16'(observed*400) || q_o != -16'(observed*400))
          $fatal(1, "full-rate symbol %0d mismatch", observed);
        observed++;
      end
      @(posedge clk_i);
    end
    @(negedge clk_i);
    valid_i = 1'b0;
    if (observed != 4 || symbols_o != 4 || position_o != 64'sd12582912)
      $fatal(1, "full-rate throughput/position mismatch");
    $display("FLEXSOC_DSP_SIM_PASS");
    $finish;
  end

  initial begin
    #10000;
    $fatal(1, "test timeout");
  end
endmodule
''', encoding="utf-8")
    result = subprocess.run([tool, "--binary", "--timing", "-Wno-fatal",
                             "--top-module", "tb", str(package), *map(str, sources), str(tb)],
                            cwd=tmp_path, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    execution = subprocess.run([str(tmp_path / "obj_dir/Vtb")], cwd=tmp_path,
                               capture_output=True, text=True, timeout=15)
    assert execution.returncode == 0, execution.stdout + execution.stderr
    assert "FLEXSOC_DSP_SIM_PASS" in execution.stdout
