"""Check authored Ethernet scenario contracts, without executing a simulator."""
from scripts.run_ip_flow import FIXTURES
from scripts.run_ip_flow import verification_interfaces

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, load_scenario, is_scenario_module


def test_ethernet_rtl_scenarios_are_executable_plans(tmp_path):
    """Build packet and CSR plans with actual MAC boundary names and independent wire expectations."""
    for source in (FIXTURES / "ethernet/dv/rtl/functional/scenarios").glob("*.py"):
        (tmp_path / source.name).write_bytes(source.read_bytes())
    names = sorted(p.stem for p in tmp_path.glob("*.py") if is_scenario_module(p))
    original = {"smoke", "reset_defaults", "control_rw", "ifg_rw", "irq_enable_rw",
                "gmii_min_1000", "gmii_pad_1000", "gmii_no_pad", "gmii_long",
                "gmii_ifg_20", "gmii_bad_fcs", "mii_100", "mii_10", "mii_phy_error"}
    additions = {"gmii_full_duplex", "mii_full_duplex", "event_burst", "tx_underflow",
                 "enable_isolation", "mailbox_update", "reset_pending"}
    assert set(names) == original | additions
    clocks = {"clk_i", "phy_gtx_clk_i", "phy_gmii_rx_clk_i", "phy_mii_tx_clk_i"}
    for name in names:
        case = load_scenario(tmp_path, name)
        assert isinstance(case, Scenario)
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
    gap = load_scenario(tmp_path, 'gmii_ifg_20')
    assert gap.expected['wire_tx'][1].min_idle_cycles == 20
    assert len(load_scenario(tmp_path, 'gmii_no_pad').expected['wire_tx'][0].records) == 8 + 59 + 4
