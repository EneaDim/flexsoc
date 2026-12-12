"""Exercise the real Single operand schedule across resets, taps and adaptation."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[3]
RTL = ROOT / "tests/fixtures/single/design/rtl/core"


@pytest.mark.eda
@pytest.mark.parametrize("taps", (1, 3, 8))
def test_single_prefetch_native(tmp_path, taps):
    """Check every consumed prefetched operand against its live array element."""
    verilator = shutil.which("verilator")
    if not verilator or not shutil.which("make") or not shutil.which("g++"):
        pytest.skip("Verilator/C++ build prerequisites unavailable")
    tb = tmp_path / "prefetch_tb.sv"
    tb.write_text(f'''module prefetch_tb;
  logic clk_i = 0;
  always #5 clk_i = ~clk_i;
  logic rst_ni = 0, commit_i = 0, adapt_i = 1;
  logic sample_valid_i = 0, result_ready_i = 0;
  logic sample_ready_o, result_valid_o, busy_o;
  logic signed [15:0] sample_i = 0, result_o;
  logic signed [17:0] taps_i[8], taps_o[8];
  logic [31:0] samples_o, updates_o, clips_o;
  int fir_checks = 0, grad_checks = 0;
  demo_equalizer #(.NumTaps({taps})) dut (
    .clk_i, .rst_ni, .commit_i, .enable_i(1'b1), .adapt_i,
    .step_shift_i(4'd3), .loop_shift_i(4'd2), .power_shift_i(4'd4),
    .target_i(32'd268435456), .threshold_i(32'd0), .taps_i,
    .sample_i, .sample_valid_i, .sample_ready_o, .result_o,
    .result_valid_o, .result_ready_i, .busy_o, .taps_o,
    .samples_o, .updates_o, .clips_o
  );
  always @(posedge clk_i) begin
    if (rst_ni && (dut.fir || dut.gradient)) begin
      if (dut.u_datapath.selected_delay_q !== dut.u_datapath.delay_q[dut.index_q] ||
          dut.u_datapath.selected_tap_q !== dut.u_datapath.tap_q[dut.index_q] ||
          dut.u_datapath.selected_gradient_q !== dut.u_datapath.gradient_q[dut.index_q])
        $fatal(1, "stale prefetched operand, tap %0d", dut.index_q);
      if (dut.fir) fir_checks++;
      if (dut.gradient) grad_checks++;
    end
  end
  initial begin
    foreach (taps_i[k]) taps_i[k] = 18'(65536 - 1234*k);
    repeat (2) @(negedge clk_i);
    rst_ni = 1;
    for (int epoch = 0; epoch < 2; epoch++) begin
      adapt_i = (epoch == 0);
      commit_i = 1;
      @(negedge clk_i); commit_i = 0;
      for (int k = 0; k < 4; k++) begin
        wait(sample_ready_o);
        sample_i = 16'(1234 + 341*k);
        sample_valid_i = 1;
        @(negedge clk_i); sample_valid_i = 0;
        wait(result_valid_o);
        repeat (2) @(negedge clk_i);
        result_ready_i = 1;
        @(negedge clk_i); result_ready_i = 0;
      end
    end
    if (fir_checks != 8*{taps} || grad_checks != 4*{taps})
      $fatal(1, "incorrect phase counts %0d %0d", fir_checks, grad_checks);
    $display("PREFETCH PASS");
    $finish;
  end
  initial begin
    #100000;
    $fatal(1, "prefetch test timeout");
  end
endmodule
''')
    equalizer = RTL / "dsp/equalizer"
    sources = [RTL / "arithmetic/demo_fixed_pkg.sv", ROOT / "hw/ips/prim/sequential/fx_prim_ff.sv",
               equalizer / "demo_equalizer_controller.sv", equalizer / "demo_equalizer_datapath.sv",
               equalizer / "demo_equalizer.sv", tb]
    build = subprocess.run([verilator, "--binary", "--timing", "--top-module", "prefetch_tb", "-Wno-fatal",
                            *map(str, sources)], cwd=tmp_path, capture_output=True, text=True, timeout=180)
    assert build.returncode == 0, build.stdout + build.stderr
    result = subprocess.run([str(tmp_path / "obj_dir/Vprefetch_tb")], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PREFETCH PASS" in result.stdout
