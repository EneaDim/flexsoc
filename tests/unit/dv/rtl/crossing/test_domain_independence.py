"""Conformance of independent clock and reset crossing assessments."""

import pytest

from flexsoc.tasks.dv.rtl.cdc.checks import run_checks as run_cdc
from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as run_rdc


@pytest.mark.component
@pytest.mark.parametrize(
    "clock, reset, cdc_count, cdc_assessment, rdc_count, rdc_rule",
    [
        pytest.param("ca", "ra", 0, None, 0, "RDC-009", id="common-domains"),
        pytest.param("cb", "ra", 1, "FAIL", 0, "RDC-009", id="clock-only"),
        pytest.param("ca", "rb", 0, None, 1, "RDC-009", id="reset-only"),
        pytest.param("cb", "rb", 1, "FAIL", 1, "RDC-009", id="both-domains"),
        pytest.param("cb", "", 1, "FAIL", 1, "RDC-010", id="resetless-receiver"),
        pytest.param("unknown_clk", "unknown_rst", 1, "REVIEW", 1, "RDC-009",
                     id="unresolved-domains"),
    ],
)
def test_domain_independence(clock, reset, cdc_count, cdc_assessment, rdc_count, rdc_rule):
    """The same observed dependency has separate clock and reset obligations."""
    # Authored semantic input, not a substitute for native elaboration.
    design = Design(inputs={name: name for name in ("ca", "cb", "ra", "rb", "data")})
    design.registers["launch"] = Register(
        "probe.launch", "ca", "ra", "posedge", "negedge", "probe.sv", 1,
        frozenset({"data"}), True, "data",
    )
    design.registers["capture"] = Register(
        "probe.capture", clock, reset, "posedge", "negedge" if reset else "",
        "probe.sv", 2, frozenset({"launch"}), True, "launch",
    )
    design.outputs.add("capture")
    config = {
        "clock_domains": [
            {"clock": "ca", "reset": "ra", "reset_polarity": "active_low"},
            {"clock": "cb", "reset": "rb", "reset_polarity": "active_low"},
        ],
        "clock_relationships": [{"clocks": ["ca", "cb"], "relation": "asynchronous"}],
    }

    # Running both consumers of the shared design must not alter either result.
    cdc = run_cdc(design, config)
    rdc = run_rdc(design, config)
    assert run_rdc(design, config) == rdc
    assert run_cdc(design, config) == cdc

    assert cdc["crossing_count"] == cdc_count
    assert rdc["crossing_count"] == rdc_count
    cdc_rules = {rule["id"]: rule for rule in cdc["checks"]}
    rdc_rules = {rule["id"]: rule for rule in rdc["checks"]}
    assert len(cdc_rules["CDC-004"]["findings"]) == cdc_count
    assert len(rdc_rules[rdc_rule]["findings"]) == rdc_count
    if cdc_count:
        item, = cdc_rules["CDC-004"]["findings"]
        assert item["source"]["name"] == "probe.launch"
        assert item["destination"]["name"] == "probe.capture"
        assert item["assessment"] == cdc_assessment
    if rdc_count:
        item, = rdc_rules[rdc_rule]["findings"]
        assert item["source"]["name"] == "probe.launch"
        assert item["destination"]["name"] == "probe.capture"
        assert item["assessment"] == "REVIEW"
    if clock == "unknown_clk":
        assert cdc_rules["CDC-001"]["status"] == "REVIEW"
        assert rdc_rules["RDC-001"]["status"] == "REVIEW"
        assert not rdc_rules["RDC-010"]["findings"]


@pytest.mark.component
@pytest.mark.parametrize("source_complete, destination_complete, source_reset, destination_reset, expected_rdc", [
    pytest.param(True, True, "ra", "ra", False, id="proven-common"),
    pytest.param(True, True, "", "ra", False, id="observed-resetless-launch"),
    pytest.param(False, True, "", "ra", True, id="unknown-launch-reset"),
    pytest.param(False, True, "", "", True, id="unknown-launch-to-resetless"),
    pytest.param(False, True, "ra", "ra", True, id="incomplete-launch-common-reset"),
    pytest.param(True, False, "ra", "ra", True, id="incomplete-capture-common-reset"),
])
def test_incomplete_event_coverage_retains_dependencies(source_complete, destination_complete,
                                                        source_reset, destination_reset, expected_rdc):
    """Only complete common events can exclude CDC/RDC dependencies."""
    design = Design(inputs={name: name for name in ("ca", "ra", "data")})
    # The all-empty event tuple is the native extractor's incomplete-process
    # representation; partially known facts must be conservative as well.
    src_clock = "ca" if source_complete or source_reset else ""
    design.registers["launch"] = Register("launch", src_clock, source_reset,
                                          "posedge" if src_clock else "", "negedge" if source_reset else "",
                                          "probe.sv", 1, frozenset({"data", "launch"}), True,
                                          events_complete=source_complete)
    design.registers["capture"] = Register("capture", "ca", destination_reset, "posedge",
                                           "negedge" if destination_reset else "", "probe.sv", 2,
                                           frozenset({"launch"}), True, "launch",
                                           events_complete=destination_complete)
    design.registers["next"] = Register("next", "ca", destination_reset, "posedge",
                                        "negedge" if destination_reset else "", "probe.sv", 3,
                                        frozenset({"capture"}), True, "capture")
    cdc = run_cdc(design, {})
    rdc = run_rdc(design, {})
    cdc_rows = next(check["findings"] for check in cdc["checks"] if check["id"] == "CDC-004")
    rdc_rows = next(check["findings"] for check in rdc["checks"] if check["id"] == "RDC-009")
    pair_cdc = [row for row in cdc_rows if row["source"]["name"] == "launch" and row["destination"]["name"] == "capture"]
    pair_rdc = [row for row in rdc_rows if row["source"]["name"] == "launch" and row["destination"]["name"] == "capture"]
    assert bool(pair_cdc) is not (source_complete and destination_complete)
    assert bool(pair_rdc) is expected_rdc
    assert not any(row["source"]["name"] == row["destination"]["name"] for row in cdc_rows + rdc_rows)
    if pair_cdc:
        assert pair_cdc[0]["relation"] == "unresolved"
        assert pair_cdc[0]["assessment"] == "REVIEW"
    if pair_rdc:
        assert pair_rdc[0]["assessment"] == "REVIEW"
        assert pair_rdc[0]["source_reset_unresolved"] is not source_complete
        assert pair_rdc[0]["destination_resetless"] is (destination_complete and not destination_reset)
        assert not next(check["findings"] for check in rdc["checks"] if check["id"] == "RDC-010")
