"""Verify the shipped Ethernet RTL source boundary (no fake simulator)."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from pathlib import Path
import re


def test_ethernet_core_is_self_contained():
    """Verify the complete authored MAC datapath and its CSR source."""
    root = TEST_REPOSITORY / "tests" / "fixtures/ethernet"
    core = root / "design/rtl/core"
    required = {"ethernet_core.sv", "ethernet_tx.sv", "ethernet_rx.sv",
                "ethernet_phy_if.sv", "lfsr.sv", "ssio_sdr_in.sv",
                "ssio_sdr_out.sv", "oddr.sv"}
    assert {p.name for p in core.glob("*.sv")} == required
    assert (root / "design/rtl/csr/ethernet.hjson").is_file()
    text = (core / "ethernet_core.sv").read_text()
    assert re.search(r"\bmodule\s+ethernet_core\b", text)
    assert "import ethernet_reg_pkg::*" in text
    for module in ("ethernet_phy_if", "ethernet_tx", "ethernet_rx"):
        assert re.search(r"\b" + module + r"\s*#\(", text), module


def test_ethernet_authored_core_real_rtl_flow(tmp_path):
    """Elaborate the actual Ethernet MAC with RegGen/Slang, never a demo core.

    Missing tools cause an explicit SKIP; an installed tool failing is FAIL.
    """
    import importlib.util
    import json
    import os
    import shutil
    import subprocess
    import sys
    import pytest

    repository = TEST_REPOSITORY
    required = ("fx", "slang")
    modules = ("hjson", "mako", "mistletoe")
    missing = [tool for tool in required if shutil.which(tool) is None]
    missing.extend(module for module in modules if importlib.util.find_spec(module) is None)
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        missing.append("vendored RegGen")
    if missing:
        pytest.skip("Ethernet real RTL prerequisites unavailable: " + ", ".join(missing))

    run = tmp_path / "ethernet_rtl"
    command = [sys.executable, str(repository / "scripts/run_ip_flow.py"),
               "--flow", "rtl", "--profile", "ethernet", "--run", str(run),
               "--period-ns", "10", "--lint"]
    environment = os.environ.copy()
    environment["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    result = subprocess.run(command, cwd=repository, env=environment,
                            text=True, capture_output=True, timeout=900, check=False)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert (run / "design/rtl/core/ethernet_core.sv").read_bytes() == (
        repository / "tests/fixtures/ethernet/design/rtl/core/ethernet_core.sv").read_bytes()
    assert len(tuple((run / "design/rtl/core").glob("*.sv"))) == 8
    assert not (run / "design/rtl/core/demo_core.sv").exists()
    assert (run / "design/rtl/csr/ethernet.hjson").read_bytes() == (
        repository / "tests/fixtures/ethernet/design/rtl/csr/ethernet.hjson").read_bytes()
    for interface in ("reg_iface", "tlul", "axi_lite"):
        variant = run / "design/rtl/interfaces" / interface
        top = (variant / "ethernet.sv")
        assert top.is_file()
        generated = top.read_text()
        assert "parameter bit PHY_MII_MODE" in generated
        assert ".PHY_MII_MODE(PHY_MII_MODE)" in generated
        assert (variant / "flist/rtl.f").is_file()
        assert (variant / "graph/graph.json").is_file()
        assert (variant / "sdc/ethernet.sdc").is_file()
        # The closure really includes the authored packet datapath, not a toy stub.
        manifest = json.loads((variant / "flist/rtl.f.json").read_text())
        source_names = {Path(path).name for path in manifest["sources"]}
        assert {"ethernet_core.sv", "ethernet_tx.sv", "ethernet_rx.sv"} <= source_names
