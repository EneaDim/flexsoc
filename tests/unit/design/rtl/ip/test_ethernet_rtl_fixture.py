"""Check authored Ethernet scenario contracts, without executing a simulator."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
from scripts.run_ip_flow import FIXTURES
from tests.support.rtl import author_ethernet_replay
from scripts.run_ip_flow import verification_interfaces

from flexsoc.tasks.dv.rtl.functional.tests import load_scenario, is_scenario_module


def test_ethernet_rtl_scenarios_are_executable_plans(tmp_path):
    """Build packet and CSR plans with actual MAC boundary names and independent wire expectations."""
    import inspect
    from pathlib import Path

    run = tmp_path / "ethernet"
    folder = author_ethernet_replay(run)
    prepare_support(folder.parent)
    names = sorted(p.stem for p in folder.glob("*.py") if is_scenario_module(p))
    original = {"smoke", "reset_defaults", "control_rw", "ifg_rw", "irq_enable_rw",
                "gmii_min_1000", "gmii_pad_1000", "gmii_no_pad", "gmii_long",
                "gmii_ifg_20", "gmii_bad_fcs", "mii_100", "mii_10", "mii_phy_error"}
    additions = {"gmii_full_duplex", "mii_full_duplex", "event_burst", "tx_underflow",
                 "enable_isolation", "mailbox_update", "reset_pending"}
    assert set(names) == original | additions
    clocks = {"clk_i", "phy_gtx_clk_i", "phy_gmii_rx_clk_i", "phy_mii_tx_clk_i"}
    for name in names:
        case = load_scenario(folder, name)
        assert Path(type(case).validate.__code__.co_filename) == folder.parent / "support/scenario.py"
        assert Path(inspect.signature(case.sequence).parameters["tb"].annotation.__init__.__code__.co_filename) == folder.parent / "support/runtime.py"
        case.validate(clocks=clocks, interfaces=verification_interfaces("ethernet"))
        if name in additions:
            assert case.requirements and case.inputs
            continue
        if name in {"smoke", "reset_defaults", "control_rw", "ifg_rw", "irq_enable_rw"}:
            assert case.expected == {"wire_tx": (), "packet_rx": ()}
            continue
        assert case.rtl_parameters["PHY_MII_MODE"] == int(name.startswith("mii"))
        assert case.rtl_parameters["TX_ENABLE_PADDING"] == int(name != "gmii_no_pad")
        assert [(action.kind, action.name) for action in case.csr_config] == [
            ("write", "CTRL"), ("expect", "CTRL"), ("write", "IFG"), ("expect", "IFG")]
        tx = case.expected["wire_tx"][0]
        assert tx.contiguous
        mii = name.startswith("mii")
        preamble = [item["data"] for item in tx.records[:16 if mii else 8]]
        assert preamble == ([5] * 15 + [13] if mii else [0x55] * 7 + [0xD5])
        assert case.expected['packet_rx'][0].records[-1]['error'] == int(name in {'gmii_bad_fcs', 'mii_phy_error'})
    replay = load_scenario(folder, "gmii_pad_1000")
    assert replay.model_vector and replay.vector_dependencies
    assert len(replay.inputs["packet_tx"]) == 42
    assert len(replay.expected["wire_tx"][0].records) == 72
    import pytest
    with pytest.raises(ValueError, match="missing"):
        load_scenario(folder, "gmii_pad_1000", seed=2)
    vector_file = run / "dv/model/results/python/vectors/gmii_pad_1000-1.json"
    vector_file.write_text(vector_file.read_text() + "\n")
    with pytest.raises(ValueError, match="current verified"):
        load_scenario(folder, "gmii_pad_1000")
    gap = load_scenario(folder, 'gmii_ifg_20')
    assert gap.expected['wire_tx'][1].min_idle_cycles == 20
    assert len(load_scenario(folder, 'gmii_no_pad').expected['wire_tx'][0].records) == 8 + 59 + 4


def test_packet_cases_expose_their_own_functional_sequence():
    """Keep the experiment visible; shared helpers may calculate data, not hide a test."""
    import ast

    folder = FIXTURES / "ethernet/dv/rtl/functional/scenarios"
    for path in sorted((*folder.glob("gmii_*.py"), *folder.glob("mii_*.py"))):
        tree = ast.parse(path.read_text())
        build = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == "build")
        sequence = next(node for node in build.body if isinstance(node, ast.AsyncFunctionDef)
                        and node.name == "sequence")
        operations = {node.attr for node in ast.walk(sequence) if isinstance(node, ast.Attribute)}
        assert {"send", "wait_checked"} <= operations, path


def test_control_rw_uses_generated_fields_and_preserves_expected_values(monkeypatch, tmp_path):
    """Check symbolic authoring with the real map template, without claiming native simulation."""
    import asyncio
    import json
    import sys
    from types import ModuleType, SimpleNamespace
    from unittest.mock import AsyncMock, call

    from flexsoc.templates.engine import templates

    # The focused input is the authored CTRL/STATUS field layout, not a bus model.
    # Offsets are irrelevant here: these calls verify paths and encoded operands.
    raw = json.loads((FIXTURES / "ethernet/design/rtl/csr/ethernet.hjson").read_text())
    registers = []
    for offset, register in enumerate(item for item in raw["registers"]
                                      if item["name"] in {"CTRL", "STATUS"}):
        fields = []
        for item in register["fields"]:
            msb, _, lsb = item["bits"].partition(":")
            fields.append({"name": item["name"], "msb": int(msb), "lsb": int(lsb or msb),
                           "swaccess": register["swaccess"], "hwaccess": register["hwaccess"],
                           "reset": 0})
        mask = sum(((1 << (f["msb"] - f["lsb"] + 1)) - 1) << f["lsb"] for f in fields)
        registers.append({"name": register["name"], "offset": offset * 4, "reset": 0,
                          "mask": mask, "fields": fields})
    source = templates.render("design/rtl/csr/regmap.py.j2", top="ethernet", top_repr="'ethernet'",
        source_names="ethernet.hjson", primary_domain_repr="'main'", readable_repr="('rw', 'ro')",
        writable_repr="('rw',)", domains=[{"name": "main", "registers": registers}])
    regmap = ModuleType("_ethernet_control_unit_map")
    monkeypatch.setitem(sys.modules, regmap.__name__, regmap)
    exec(compile(source, "ethernet_regmap.py", "exec"), regmap.__dict__)
    tb = SimpleNamespace(regmap=regmap, drive=AsyncMock(), write=AsyncMock(),
                         check=AsyncMock(), poll=AsyncMock())
    import shutil
    folder = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(FIXTURES / "ethernet/dv/rtl/functional/scenarios", folder)
    prepare_support(folder.parent)
    case = load_scenario(folder, "control_rw")
    asyncio.run(case.sequence(tb))
    tb.drive.assert_awaited_once_with("clk_i", phy_speed_i=2, phy_speed_valid_i=1)
    assert tb.write.await_args_list == tb.check.await_args_list == [
        call("main.CTRL", value) for value in (1, 2, 3, 0)]
    assert tb.poll.await_args_list == [call("main.STATUS", value, mask=0x3f, timeout_cycles=1000)
                                      for value in (0x0e, 0x16, 0x1e, 0x06)]
