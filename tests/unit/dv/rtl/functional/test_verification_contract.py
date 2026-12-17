"""Verify the authored Ethernet closure plans, without simulating a DUT."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
from dataclasses import asdict
import binascii
import hashlib
import shutil

import yaml

import pytest
from flexsoc.tasks.spec.documents import SpecDocuments
from flexsoc.tasks.dv.rtl.functional.tests import load_scenario, scenario_sources
from scripts.run_ip_flow import FIXTURES, fixture_settings

ROOT = FIXTURES / "ethernet"
SCENARIOS = ROOT / "dv/rtl/functional/scenarios"
NEW = {"gmii_full_duplex", "mii_full_duplex", "event_burst", "tx_underflow",
       "enable_isolation", "mailbox_update", "reset_pending"}
HISTORICAL = {"TP-AB-FCS", "TP-AB-TX", "TP-AB-RX", "TP-AB-PHY"}
GATE_ALLOCATIONS = {"TP-CDC", "TP-L2"}


@pytest.fixture
def scenario_folder(tmp_path):
    """Generate local support beside a copy of the authored scenarios."""
    folder = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(SCENARIOS, folder)
    prepare_support(folder.parent)
    return folder


def test_native_allocations_preserve_gate_ownership(scenario_folder):
    """Every scenario is allocated; historical comparisons and native gates are distinct."""
    plan = SpecDocuments(ROOT / "spec").read()["testplan"]
    names = {path.stem for path in scenario_sources(SCENARIOS)}
    assert len(names) == 21 and NEW <= names
    assert {name for row in plan.values() for name in row["rtl_tests"]} == names
    assert {key for key, row in plan.items() if row["level"] == "L2" and not row["rtl_tests"]} == GATE_ALLOCATIONS
    assert plan["TP-CDC"]["qualification_gates"] == ["cdc", "rdc"]
    assert set(plan["TP-L2"]["qualification_gates"]) == {"graph", "sdc", "lint", "cdc", "rdc", "formal", "functional", "coverage"}
    assert not HISTORICAL & plan.keys()
    historical = yaml.safe_load((ROOT / "spec/testplan.yaml").read_text())["historical_items"]
    assert {row["id"] for row in historical} == HISTORICAL
    assert all(row["disposition"] == "MIGRATION_ONLY_NOT_REVERIFIED" and row["status"] == "EVIDENCE_REQUIRED" for row in historical)
    requirements = yaml.safe_load((ROOT / "spec/requirements.yaml").read_text())
    assert {row["id"] for row in requirements["historical_requirements"]} == {"REQ-QUAL-01", "REQ-TX-05"}
    assert all(row["verification_status"] == "NOT_CLOSED" for row in requirements["historical_requirements"])
    assert plan["TP-FPGA"]["level"] == "L5"
    for name in NEW:
        case = load_scenario(scenario_folder, name)
        assigned = {req for row in plan.values() if name in row["rtl_tests"] for req in row["requirements"]}
        assert case.requirements and set(case.requirements) <= assigned


@pytest.mark.parametrize("name", sorted(NEW))
def test_new_plans_validate_against_real_interface_contract(name, scenario_folder):
    """All new scenarios must build with actual declared fields, clocks and parameters."""
    config = fixture_settings("ethernet")
    scenario = load_scenario(scenario_folder, name, seed=7)
    scenario.validate(clocks={domain["clock"] for domain in config["clock_domains"]},
                      interfaces=config["verification_interfaces"])
    assert scenario.name == name and scenario.seed == 7
    assert scenario.inputs and scenario.requirements
    assert scenario.rtl_parameters["PHY_MII_MODE"] == int(name in {"mii_full_duplex", "reset_pending"})
    assert scenario.rtl_parameters["TX_ENABLE_PADDING"] == int(name != "tx_underflow")
    if name != "tx_underflow":
        assert not scenario.ignored_outputs
    else:
        assert set(scenario.ignored_outputs) == {"wire_tx"}
        assert scenario.expected["packet_rx"]


@pytest.mark.parametrize("name,mii", [("gmii_full_duplex", False), ("mii_full_duplex", True)])
def test_full_duplex_vectors_are_independent_reproducible(name, mii, scenario_folder):
    """The two directions use distinct payloads and an independent CRC expectation."""
    case = load_scenario(scenario_folder, name, seed=7)
    same = load_scenario(scenario_folder, name, seed=7)
    other = load_scenario(scenario_folder, name, seed=8)
    assert case.inputs == same.inputs
    assert {name: tuple(map(asdict, frames)) for name, frames in case.expected.items()} == {
        name: tuple(map(asdict, frames)) for name, frames in same.expected.items()}
    assert case.inputs != other.inputs
    tx = bytes(item["data"] for item in case.inputs["packet_tx"])
    rx = bytes(item["data"] for item in case.expected["packet_rx"][0].records)
    assert tx[:len(rx)] != rx and len(tx) == 256 and len(rx) == 192
    for data, records in ((tx, case.expected["wire_tx"][0].records), (rx, case.inputs["wire_rx"])):
        symbols = [item["data"] for item in records]
        if mii:
            symbols = [lo | hi << 4 for lo, hi in zip(symbols[::2], symbols[1::2])]
        assert bytes(symbols) == b"\x55" * 7 + b"\xd5" + data + binascii.crc32(data).to_bytes(4, "little")


def test_event_burst_vectors_and_clock_ratio(scenario_folder):
    """The source emits multiple distinguishable errors between CSR observations."""
    case = load_scenario(scenario_folder, "event_burst", seed=7)
    frames = case.expected["packet_rx"]
    assert len(frames) == 12
    assert sum(frame.records[-1]["error"] for frame in frames) == 8
    wire = case.inputs["wire_rx"]
    assert sum(record["error"] for record in wire) == 4
    assert len(wire) == 12 * 72
    assert case.clock_periods["clk_i"] > 2 * 84 * case.clock_periods["phy_gmii_rx_clk_i"]
    # Independently inspect each supplied frame and separate FCS from PHY errors.
    bad = 0
    for start in range(0, len(wire), 72):
        frame = bytes(item["data"] for item in wire[start:start + 72])
        bad += int(binascii.crc32(frame[8:-4]).to_bytes(4, "little") != frame[-4:])
    assert bad == 4


def test_specification_hashes_are_current():
    """Retain the fixture's published specification provenance without rewriting it."""
    readme = (ROOT / "README.md").read_text()
    for name in ("cds.md", "tds.md", "requirements.yaml", "testplan.yaml"):
        path = ROOT / "spec" / name
        assert f"{hashlib.sha256(path.read_bytes()).hexdigest()}  spec/{name}" in readme


@pytest.mark.parametrize("gates,level", [([], "L2"), (["qualification"], "L2"),
    (["cdc", "cdc"], "L2"), (["unknown"], "L2"), ("cdc", "L2"),
    (["cdc"], "L1"), (["rdc"], "L5"), ([{}], "L2")])
def test_invalid_gate_allocations_are_rejected(tmp_path, gates, level):
    """Reject self-references, malformed allocations and non-L2 delegation."""
    spec = tmp_path / "spec"
    shutil.copytree(ROOT / "spec", spec)
    path = spec / "testplan.yaml"
    document = yaml.safe_load(path.read_text())
    row = next(item for item in document["items"] if item["id"] == "TP-CDC")
    row.update(qualification_gates=gates, qualification_level=level)
    path.write_text(yaml.safe_dump(document))
    result = SpecDocuments(spec).read()
    assert any("invalid L2 qualification_gates" in error for error in result["errors"])
    assert "TP-CDC" not in result["testplan"]
