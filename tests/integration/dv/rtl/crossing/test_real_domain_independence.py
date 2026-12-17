"""Validate the clock/reset domain matrix using actual elaborated RTL."""

import json
import shutil
import subprocess

import pytest

from flexsoc.tasks.dv.rtl.cdc.checks import run_checks as run_cdc
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as run_rdc
from tests.support.rtl import require_slang


@pytest.mark.eda
@pytest.mark.parametrize(
    "clock, reset, cdc_count, rdc_count, rdc_rule",
    [
        pytest.param("ca", "ra", 0, 0, "RDC-009", id="common-domains"),
        pytest.param("cb", "ra", 1, 0, "RDC-009", id="clock-only"),
        pytest.param("ca", "rb", 0, 1, "RDC-009", id="reset-only"),
        pytest.param("cb", "rb", 1, 1, "RDC-009", id="both-domains"),
        pytest.param("cb", "", 1, 1, "RDC-010", id="resetless-receiver"),
    ],
)
def test_real_domain_independence(tmp_path, clock, reset, cdc_count, rdc_count, rdc_rule):
    """The independent reset/clock topology, not the number of findings, is the oracle."""
    require_slang()
    source = tmp_path / "probe.sv"
    ast = tmp_path / "ast.json"
    reset_event = f" or negedge {reset}" if reset else ""
    reset_guard = f"if (!{reset}) capture <= 1'b0; else " if reset else ""
    source.write_text(f"""module probe(input logic ca, cb, ra, rb, data,
  output logic capture);
  logic launch;
  always_ff @(posedge ca or negedge ra)
    if (!ra) launch <= 1'b0; else launch <= data;
  always_ff @(posedge {clock}{reset_event})
    {reset_guard}capture <= launch;
endmodule
""")
    process = subprocess.run(
        [shutil.which("slang"), "--single-unit", "--top", "probe",
         "--disable-instance-caching", "--ast-json", str(ast),
         "--ast-json-source-info", str(source)],
        capture_output=True, text=True, timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    config = {
        "clock_domains": [
            {"clock": "ca", "reset": "ra", "reset_polarity": "active_low"},
            {"clock": "cb", "reset": "rb", "reset_polarity": "active_low"},
        ],
        "clock_relationships": [{"clocks": ["ca", "cb"], "relation": "asynchronous"}],
    }
    design = load_design(json.loads(ast.read_text()), "probe", config)

    cdc = run_cdc(design, config)
    rdc = run_rdc(design, config)
    assert run_cdc(design, config) == cdc
    assert run_rdc(design, config) == rdc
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
        assert item["assessment"] == "FAIL"
    if rdc_count:
        item, = rdc_rules[rdc_rule]["findings"]
        assert item["source"]["name"] == "probe.launch"
        assert item["destination"]["name"] == "probe.capture"
        assert item["assessment"] == "REVIEW"


@pytest.mark.eda
def test_real_incomplete_launch_events(tmp_path):
    """An unsupported multi-edge process is not evidence of a resetless launch."""
    require_slang()
    source = tmp_path / "probe.sv"
    ast = tmp_path / "ast.json"
    source.write_text("""module probe(input logic ca, cb, ra, data,
  output logic capture);
  logic launch;
  always @(posedge ca or posedge cb) launch <= data;
  always_ff @(posedge ca or negedge ra)
    if (!ra) capture <= 1'b0; else capture <= launch;
endmodule
""")
    process = subprocess.run(
        [shutil.which("slang"), "--single-unit", "--top", "probe",
         "--disable-instance-caching", "--ast-json", str(ast),
         "--ast-json-source-info", str(source)],
        capture_output=True, text=True, timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    config = {"clock_domains": [{"clock": "ca", "reset": "ra", "reset_polarity": "active_low"}]}
    design = load_design(json.loads(ast.read_text()), "probe", config)
    launch, = [reg for reg in design.registers.values() if reg.name == "probe.launch"]
    assert not launch.events_complete
    cdc = {row["id"]: row for row in run_cdc(design, config)["checks"]}
    rdc = {row["id"]: row for row in run_rdc(design, config)["checks"]}
    clock_crossing, = cdc["CDC-004"]["findings"]
    reset_crossing, = rdc["RDC-009"]["findings"]
    for crossing in (clock_crossing, reset_crossing):
        assert crossing["source"]["name"] == "probe.launch"
        assert crossing["destination"]["name"] == "probe.capture"
        assert crossing["assessment"] == "REVIEW"
    assert clock_crossing["relation"] == "unresolved"
    assert reset_crossing["source_reset_unresolved"]
    assert not rdc["RDC-010"]["findings"]
