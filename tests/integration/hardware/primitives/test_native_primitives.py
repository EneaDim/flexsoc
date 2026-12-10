"""Compile and execute the local RTL library with a genuine Verilator binary."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import shutil
import subprocess

import pytest

ROOT = TEST_REPOSITORY
LIBRARY = ROOT / "hw/ips/prim"
FIXTURES = ROOT / "tests/fixtures/prim"


def run_native(tmp_path, top, expected, *parameters, invalid=False):
    """Compile the library and execute a directed self-checking RTL fixture."""
    tool = shutil.which("verilator")
    if tool is None:
        pytest.skip("Verilator unavailable")
    package = LIBRARY / "control/fx_prim_reg_pkg.sv"
    sources = [package, *sorted(path for path in LIBRARY.glob("*/fx_prim_*.sv") if path != package)]
    result = subprocess.run(
        [tool, "--binary", "--timing", "--assert", "-Wno-fatal", "--timescale", "1ns/1ps",
         "--top-module", top, *parameters, *map(str, sources), str(FIXTURES / f"{top}.sv")],
        cwd=tmp_path, capture_output=True, text=True, timeout=180,
    )
    if invalid and result.returncode != 0:
        assert expected in result.stdout + result.stderr, (result.stdout, result.stderr)
        return
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = subprocess.run([str(tmp_path / "obj_dir" / f"V{top}")], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30)
    if invalid:
        assert result.returncode != 0 and expected in result.stdout + result.stderr, (
            result.stdout, result.stderr)
    else:
        assert result.returncode == 0 and expected in result.stdout, (result.stdout, result.stderr)


def test_basic_primitives(tmp_path):
    """Exercise arithmetic, FF, signal processing, clocking, arbitration and register policies."""
    run_native(tmp_path, "basic_tb", "PRIMITIVE_BASIC_PASS")


@pytest.mark.parametrize("depth,asynchronous", ((1, False), (3, False), (4, False), (2, True), (4, True)))
def test_fifo(tmp_path, depth, asynchronous):
    """Exercise every slot, stalled transfers, wraparound and coordinated reset."""
    run_native(tmp_path, "fifo_tb", "PRIMITIVE_FIFO_PASS", f"-GDepth={depth}",
               f"-GAsync={int(asynchronous)}")


@pytest.mark.parametrize("depth", (1, 3, 4))
def test_lifo(tmp_path, depth):
    """Exercise stack capacity, ordering, replacement and reset at boundary depths."""
    run_native(tmp_path, "lifo_tb", "PRIMITIVE_LIFO_PASS", f"-GDepth={depth}")


def test_cdc_handshake(tmp_path):
    """Exercise bundled-data handshakes with independent clocks and backpressure."""
    run_native(tmp_path, "cdc_tb", "PRIMITIVE_CDC_PASS")


def test_fifo_invalid_async_depth(tmp_path):
    """Reject non-power-of-two asynchronous depth through the native parameter guard."""
    run_native(tmp_path, "fifo_tb", "fx_prim_fifo: invalid depth or width",
               "-GDepth=3", "-GAsync=1", invalid=True)
