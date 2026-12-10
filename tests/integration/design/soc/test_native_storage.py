"""Exercise the shared RTL storage with a real native simulator."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import shutil
import subprocess

import pytest

ROOT = TEST_REPOSITORY


@pytest.mark.parametrize("width", (32, 64))
def test_storage_transactions(tmp_path, width):
    """Check real byte writes, ROM contents, completion policy and reset retention."""
    tool = shutil.which("verilator")
    if tool is None:
        pytest.skip("Verilator unavailable")
    (tmp_path / "init.hex").write_text(
        "\n".join(f"{word:0{width // 4}x}" for word in (0x12345678, 0xabcdef01, 0x87654321))
        + "\n", encoding="ascii")
    result = subprocess.run([tool, "--binary", "--timing", "--assert", "-Wno-fatal",
                             "--timescale", "1ns/1ps", "--top-module", "storage_tb",
                             f"-GDataWidth={width}", str(ROOT / "hw/ips/prim/storage/fx_prim_ram.sv"),
                             str(ROOT / "hw/ips/prim/storage/fx_prim_rom.sv"),
                             str(ROOT / "hw/ips/prim/soc/memory/soc_memory.sv"),
                             str(ROOT / "tests/fixtures/soc/memory/storage_tb.sv")],
                            cwd=tmp_path, text=True, capture_output=True, timeout=180)
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = subprocess.run([str(tmp_path / "obj_dir/Vstorage_tb")], cwd=tmp_path,
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0 and "SOC_STORAGE_PASS" in result.stdout, (result.stdout, result.stderr)
