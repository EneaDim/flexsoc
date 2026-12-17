"""Verify the selected upstream source closure and generated first-boot profile."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import shutil
from runpy import run_path
from pathlib import Path

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.firmware import rom_images
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.interconnect import tlul_gen, reg_iface_gen, axi_gen

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/ibex_boot"


def profile(interface="tlul"):
    """Use the authored E2E configuration, not an invented SoC."""
    settings, doc, xbar = (json.loads((FIXTURE / name).read_text())
                           for name in ("settings.json", "soc.hjson", "xbar.hjson"))
    # The fixture module is also used by the native public-flow E2E.
    from runpy import run_path
    run_path(str(FIXTURE / "profile.py"))["select_fabric"](doc, xbar, interface)
    composition = Composition.parse(doc, settings)
    return settings, composition, Topology.parse(xbar, composition, settings)


@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
def test_ibex_source_closure_and_memory_binding(tmp_path, interface):
    """Verify real sealed peripherals, upstream bytes and independent master bindings."""
    if not (ROOT / "vendor/lowrisc_ibex/rtl/ibex_core.sv").is_file():
        pytest.skip("pinned Ibex not materialized")
    settings, composition, topology = profile(interface)
    imported = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path / "selected").resolve(composition)
    assert imported["instances"]["cpu0"]["scope"] == "SCOPE_GAP"
    assert imported["instances"]["uart0"]["scope"] == "SCOPE_GAP"
    uart = next(node for node in topology.nodes if node.endpoint == "uart0.csr")
    assert uart.ranges == ((0x80002000, 0x20),)
    assert all("uart_csr" in targets for targets in topology.connections.values())
    assert any(name.endswith("/ibex_core.sv") for name in imported["sources"])
    wrapper = "shared/hw/soc/rtl/ibex.sv"
    assert imported["sources"].index(wrapper) > next(
        i for i, name in enumerate(imported["sources"]) if name.endswith("/ibex_core.sv"))
    assert wrapper in imported["files"]
    storage = "shared/hw/ips/prim/soc/memory/soc_memory.sv"
    assert storage in imported["sources"] and storage in imported["files"]
    for primitive in ("fx_prim_ram", "fx_prim_rom"):
        source = f"shared/hw/ips/prim/storage/{primitive}.sv"
        assert source in imported["files"]
        assert imported["sources"].index(source) < imported["sources"].index(storage)
    assert f"shared/hw/ips/prim/soc/adapters/req_rsp_to_{interface}.sv" in imported["sources"]
    adapter = "soc_tlul_memory" if interface == "tlul" else "soc_reg_memory"
    assert f"shared/hw/ips/prim/soc/memory/{adapter}.sv" in imported["sources"]
    if interface == "axi_lite":
        assert any(name.endswith("/axi_lite_to_reg.sv") for name in imported["sources"])
    ports = validate_bindings(composition, topology, imported, settings)
    assert ports["timer_irq_o"] == {"direction": "Out", "width": 1}
    (tmp_path / "rom.hex").write_text("00000013\n12345678\n")
    images = rom_images(tmp_path, composition, topology)
    top = {"tlul": tlul_gen, "reg_iface": reg_iface_gen, "axi_lite": axi_gen}[interface].render_top(
        composition, topology, settings, ports, images)
    assert ".irq_timer_i(timer_irq_o)" in top
    assert ".instr_req_o(host_cpu_instruction_req)" in top
    assert ".data_req_o(host_cpu_data_req)" in top
    assert top.count(f"req_rsp_to_{interface} #(") == 3
    # Both the CSR and the native host are bound on the same UART instance.
    uart_instance = top.split("u_uart0 (", 1)[1].split("\n  );", 1)[0]
    assert ".req_o(host_uart_host_req)" in uart_instance
    csr_port = {"tlul": ".tl_i(tl_uart_csr_h2d)",
                "reg_iface": ".reg_req_i(local_uart0_req)",
                "axi_lite": ".axi_lite_i(local_uart0_req)"}[interface]
    assert csr_port in uart_instance
    assert top.count(f"{adapter} #(") == 2
    assert "always_ff" not in top
    if interface == "axi_lite":
        assert top.count("axi_lite_to_reg #(") == 2
    assert ".ImageWords(2)" in top
    assert top.index("32'h12345678") < top.index("32'h00000013")
    assert "default: '0" not in top.split(".Image(", 1)[1].split("),", 1)[0]


def test_rom_input_rejects_bad_word_and_oversize(tmp_path):
    """Reject corrupt and out-of-aperture input rather than silently truncating."""
    _, composition, topology = profile()
    path = tmp_path / "rom.hex"
    for invalid in ("", "@0000\n", "123456789\n", "00000000\n" * 4097):
        path.write_text(invalid)
        with pytest.raises(ValueError, match="within the ROM aperture"):
            rom_images(tmp_path, composition, topology)


def test_ibex_scenario_contract(tmp_path):
    """Load both real scenarios and check their shared, evidence-owned serial timing."""
    from flexsoc.tasks.dv.rtl.functional.tests import load_scenario, scenario_sources

    relative = Path("dv/rtl/functional/scenarios")
    root = tmp_path / relative
    root.mkdir(parents=True)
    (root / "__init__.py").write_text("")
    for name in ("ibex_boot.py", "ibex_smoke.py", "_uart_timing.py"):
        shutil.copyfile(FIXTURE / relative / name, root / name)
    shutil.copyfile(FIXTURE.parent / "uart_tlul" / relative / "host_system.py", root / "_uart_peer.py")
    prepare_support(root.parent)
    assert {source.stem for source in scenario_sources(root)} == {"ibex_boot", "ibex_smoke"}
    timing = run_path(str(root / "_uart_timing.py"))
    assert timing["BIT_CYCLES"] == round((1 << 20) / timing["NCO"])
    assert timing["BAUD"] <= 1_000_000
    for name in ("ibex_boot", "ibex_smoke"):
        scenario = load_scenario(root, name)
        scenario.validate(clocks={"clk_i"}, interfaces={})
        assert scenario.timeout_us > 0
        assert not scenario.csr_config and not scenario.rtl_parameters
