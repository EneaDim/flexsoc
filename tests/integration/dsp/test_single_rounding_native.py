"""Exercise the actual fixed-point SystemVerilog package on Verilator."""
from pathlib import Path
import random
import runpy
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2] / "fixtures/single"


@pytest.mark.eda
def test_single_rounding_native(tmp_path):
    """Check signed extrema, ties and random vectors against the Python reference."""
    verilator = shutil.which("verilator")
    if not verilator or not shutil.which("make") or not shutil.which("g++"):
        pytest.skip("Verilator/C++ build prerequisites unavailable")
    reference = runpy.run_path(str(ROOT / "design/model/dsp_model/arithmetic/fixed.py"))["round_shift"]
    rng = random.Random(138)
    mask = (1 << 64) - 1
    vectors = []
    for shift in range(64):
        half = 1 << max(0, shift - 1)
        values = {-(1 << 63), (1 << 63) - 1, -1, 0, 1}
        values |= {base + delta for base in (-3 * half, -half, half, 3 * half)
                   for delta in (-1, 0, 1) if -(1 << 63) <= base + delta < (1 << 63)}
        values |= {rng.randrange(-(1 << 63), 1 << 63) for _ in range(16)}
        vectors.extend((value, shift, reference(value, shift)) for value in sorted(values))
    data = tmp_path / "vectors.hex"
    data.write_text("".join(f"{value & mask:016x}{shift:02x}{expected & mask:016x}\n"
                            for value, shift, expected in vectors))
    tb = tmp_path / "rounding_tb.sv"
    tb.write_text(f'''module rounding_tb;
  import demo_fixed_pkg::*;
  logic [135:0] vectors [{len(vectors)}];
  initial begin
    $readmemh("vectors.hex", vectors);
    foreach (vectors[i]) begin
      if (rne_right(wide_t'(vectors[i][135:72]), vectors[i][69:64]) !==
          wide_t'(vectors[i][63:0])) begin
        $fatal(1, "rounding mismatch at vector %0d", i);
      end
    end
    $display("ROUNDING PASS %0d", {len(vectors)});
    $finish;
  end
endmodule
''')
    package = ROOT / "design/rtl/core/arithmetic/demo_fixed_pkg.sv"
    build = subprocess.run([verilator, "--binary", "--timing", "--top-module", "rounding_tb",
                            "-Wno-fatal", str(package), str(tb)], cwd=tmp_path,
                           capture_output=True, text=True, timeout=180)
    assert build.returncode == 0, build.stdout + build.stderr
    result = subprocess.run([str(tmp_path / "obj_dir/Vrounding_tb")], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"ROUNDING PASS {len(vectors)}" in result.stdout
