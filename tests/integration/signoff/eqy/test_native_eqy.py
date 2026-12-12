"""Run the actual EQY strategy on a small matching or nonmatching netlist."""
import shutil

import pytest

from flexsoc.tasks.core.pdk.views import Technology
from flexsoc.tasks.signoff.eqy.eqy import run_eqy


@pytest.mark.eda
@pytest.mark.parametrize("same", (True, False))
def test_native_eqy(tmp_path, same):
    """Require native proof markers and do not accept a mismatched gate design."""
    if any(shutil.which(name) is None for name in ("eqy", "yosys", "sby", "bitwuzla")):
        pytest.skip("pinned EQY toolchain unavailable")
    tech = Technology.read(Technology.defaults())
    rtl = tmp_path / "gold.sv"
    rtl.write_text("module demo(input logic a, output logic y); assign y = a; endmodule\n")
    listing = tmp_path / "rtl.f"
    listing.write_text(str(rtl) + "\n")
    gate = tmp_path / "gate.v"
    cell = "BUF_X1" if same else "INV_X1"
    pin = "Z" if same else "ZN"
    gate.write_text(f"module demo(input a, output y); {cell} g (.A(a), .{pin}(y)); endmodule\n")
    result = run_eqy(tmp_path, "demo", "post_syn", listing, rtl, gate, tech, {}, False, 5)
    if same:
        assert result["status"] == "PASS" and result["proof_markers"] == ["PASS"]
    else:
        assert result["status"] == "FAIL" and "PASS" not in result["proof_markers"]
        assert "FAIL" in result["partition_statuses"].values(), result
