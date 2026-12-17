"""Check actual authored configuration, specification links and scenario plans."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
import json
import shutil

import pytest
from scripts.run_ip_flow import FIXTURES, fixture_languages
from flexsoc.tasks.config.config import ConfigTask, ConfigRequest
from flexsoc.tasks.spec.documents import SpecDocuments
from flexsoc.tasks.dv.rtl.functional.tests import load_scenario, scenario_sources


@pytest.mark.parametrize("profile,count", (("gpio", 9), ("rv_timer", 10), ("uart", 20), ("ethernet", 21)))
def test_peripheral_sources(tmp_path, monkeypatch, profile, count):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    root = FIXTURES / profile
    config = json.loads((root / "config/settings.json").read_text())
    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, config)).run()
    ConfigTask(ConfigRequest("validate", run)).run()
    assert config["name"] == profile and config["version"] == "1.0.0"
    assert fixture_languages(profile) == ("python",)
    plan = SpecDocuments(root / "spec").read()["testplan"]
    folder = root / "dv/rtl/functional/scenarios"
    names = {path.stem for path in scenario_sources(folder)}
    assert len(names) == count
    assert {name for row in plan.values() for name in row["rtl_tests"]} == names
    if profile == "ethernet":
        from tests.support.rtl import author_ethernet_replay

        folder = author_ethernet_replay(run)
    else:
        folder = run / "dv/rtl/functional/scenarios"
        shutil.copytree(root / "dv/rtl/functional/scenarios", folder)
        shutil.copytree(root / "design/model", run / "design/model")
    prepare_support(folder.parent)
    for name in names:
        scenario = load_scenario(folder, name)
        scenario.validate(clocks={domain["clock"] for domain in config["clock_domains"]},
                          interfaces=config["verification_interfaces"])
        if profile == "uart":
            assert scenario.rtl_parameters == {"EnableHost": int(name.startswith("host_"))}
    # Ethernet preserves functional allocations and delegates native structural gates.
    if profile == "ethernet":
        assert plan["TP-FPGA"]["level"] == "L5"
        assert plan["TP-FPGA"]["requirements"] == ["REQ-PHY-01", "REQ-PHY-02"]
        assert set(plan["TP-FULL-RTL-CSR"]["rtl_tests"]) == {
            "reset_defaults", "control_rw", "ifg_rw", "irq_enable_rw", "gmii_ifg_20", "gmii_bad_fcs",
        }
        assert plan["TP-FULL-RTL-CSR"]["level"] == "L2"
        assert plan["TP-FULL-RTL"]["requirements"] == ["REQ-CSR-06", "REQ-RX-04"]
        assert {name for name, row in plan.items() if row["level"] == "L2" and not row["rtl_tests"]} == {
            "TP-CDC", "TP-L2",
        }
        assert plan["TP-CDC"]["qualification_gates"] == ["cdc", "rdc"]
        assert set(plan["TP-L2"]["qualification_gates"]) == {
            "graph", "sdc", "lint", "cdc", "rdc", "formal", "functional", "coverage",
        }
    else:
        assert all(row["rtl_tests"] for row in plan.values())


@pytest.mark.parametrize("name,checkpoints", (
    ("fifo_reset", (("WDATA", 0x34, 0x10002), ("FIFO_CTRL", 1, 2), ("FIFO_CTRL", 2, 0))),
    ("host_ownership", (("FIFO_CTRL", 1, 0),)),
))
def test_uart_registered_fifo_effects(name, checkpoints, tmp_path):
    """The bus response can precede a registered FIFO write or clear effect."""
    import asyncio
    from unittest.mock import AsyncMock, call

    folder = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(FIXTURES / "uart/dv/rtl/functional/scenarios", folder)
    shutil.copytree(FIXTURES / "uart/design/model", tmp_path / "design/model")
    prepare_support(folder.parent)
    scenario = load_scenario(folder, name)
    ctx = AsyncMock()
    asyncio.run(scenario.sequence(ctx))
    for register, value, expected in checkpoints:
        start = ctx.mock_calls.index(call.write(register, value))
        assert ctx.mock_calls[start + 1:start + 3] == [
            call.wait_cycles("clk_i", 1), call.check("FIFO_STATUS", expected),
        ]


def test_uart_host_boot_sequence(tmp_path):
    """The autonomous host scenario never uses the device CSR interface."""
    import asyncio
    from unittest.mock import AsyncMock, call

    folder = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(FIXTURES / "uart/dv/rtl/functional/scenarios", folder)
    shutil.copytree(FIXTURES / "uart/design/model", tmp_path / "design/model")
    prepare_support(folder.parent)
    scenario = load_scenario(folder, "host_boot")
    assert scenario.rtl_parameters == {"EnableHost": 1}
    assert scenario.timeout_us >= 3000
    ctx = AsyncMock()
    async def parallel(*coroutines):
        await asyncio.gather(*coroutines)
    ctx.parallel.side_effect = parallel
    asyncio.run(scenario.sequence(ctx))
    ctx.reset.assert_awaited_once_with(cycles=8)
    ctx.write.assert_not_awaited()
    ctx.read.assert_not_awaited()
    ctx.check.assert_not_awaited()
    assert call.check_signals("clk_i", req_o=1, addr_o=0x10000080,
                              we_o=1, wdata_o=0x76543210, be_o=15) in ctx.mock_calls
    assert call.check_signals("clk_i", req_o=1, addr_o=0x10000080,
                              we_o=0, wdata_o=0, be_o=15) in ctx.mock_calls
    assert call.wait_cycles("clk_i", 868) in ctx.mock_calls
