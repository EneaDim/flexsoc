"""Verify terminal previews, exact check filtering and unmodified detail data."""
from copy import deepcopy

from flexsoc.interfaces.cli.dv.rtl.crossing_output import render_screening


def test_readable_bounded_details(capsys):
    """Preserve all findings in the result while printing a bounded preview."""
    findings = [{"check": "CDC-004", "status": "REVIEW", "message": f"Finding {n}",
                 "source": {"name": f"top.launch{n}", "file": "/tmp/work/core.sv", "line": 12},
                 "destination": {"name": "top.receive", "file": "/tmp/work/core.sv", "line": 13},
                 "obligation": "Prove the receiving protocol."} for n in range(5)]
    data = {"scope": "cdc", "top": "top", "interface": "axi_lite", "technical_status": "REVIEW",
            "freshness": "CLEAN", "integrity": "VERIFIED", "upstream": "CLEAN", "report": "cdc.rpt",
            "details": {"checks": [{"id": "CDC-004", "name": "Crossing", "status": "REVIEW", "coverage": "PARTIAL",
                                    "finding_count": 5, "findings": findings}],
                        "clock_domains": [["clk_a", "posedge"]], "crossing_count": 5,
                        "limitations": ["Opaque expression at top.u0:1", "Opaque expression at top.u1:2"]}}
    before = deepcopy(data)
    render_screening(data, "show")
    text = capsys.readouterr().out
    assert "3 of 5 findings" in text and "Finding 4" not in text
    assert '"source":' not in text and "/tmp/work/core.sv" not in text
    assert "--debug CDC-004" in text and "core.sv:12" in text
    assert "Analysis coverage diagnostics (grouped)" in text
    render_screening(data, "debug", "CDC-004")
    text = capsys.readouterr().out
    assert "5 of 5 findings" in text and "Finding 4" in text
    for action in ("run", "summary", "validate"):
        render_screening(data, action)
        compact = capsys.readouterr().out
        assert "Structural checks" not in compact
        assert "Technical status" in compact and "Report: cdc.rpt" in compact
    assert data == before


def test_new_classifications_are_visible_in_preview(capsys):
    """Show compact topology details without dumping the complete storage inventory."""
    finding = {"check": "CDC-016", "status": "REVIEW", "message": "Pointer-indexed storage candidate",
               "classification": "DUAL_CLOCK_STORAGE_CANDIDATE", "storage": [{"memory": "top.mem"}],
               "receivers": ["top.q", "top.r"], "obligation": "Prove pointer behavior."}
    data = {"scope": "cdc", "top": "top", "interface": "axi_lite", "technical_status": "REVIEW",
            "freshness": "CLEAN", "integrity": "VERIFIED", "upstream": "CLEAN", "report": "cdc.rpt",
            "details": {"checks": [{"id": "CDC-016", "name": "FIFO", "status": "REVIEW", "coverage": "PARTIAL",
                                    "finding_count": 1, "findings": [finding]}]}}
    render_screening(data, "show")
    text = capsys.readouterr().out
    assert "DUAL_CLOCK_STORAGE_CANDIDATE" in text and "Observed storage: 1 association(s)" in text
    assert "Affected receivers: 2" in text and "top.mem" not in text
    render_screening(data, "debug", "CDC-016")
    assert "top.mem" in capsys.readouterr().out


def test_crossing_assessment_separate_from_check_status(capsys):
    """Display a local PASS without relabeling the overall partial analysis."""
    item = {"check": "CDC-004", "status": "REVIEW", "message": "Direct chain",
            "assessment": "PASS", "assessment_reason": "Observed topology", "assessment_obligation": "Confirm pulse stability"}
    data = {"scope": "cdc", "top": "top", "interface": "reg_iface", "technical_status": "REVIEW",
            "freshness": "CLEAN", "integrity": "VERIFIED", "upstream": "CLEAN", "report": "cdc.rpt",
            "details": {"checks": [{"id": "CDC-004", "name": "Crossing", "status": "REVIEW", "coverage": "PARTIAL",
                                    "finding_count": 1, "findings": [item]}],
                        "assessment_counts": {"PASS": 1, "FAIL": 0, "REVIEW": 0}, "crossing_count": 1}}
    render_screening(data, "debug", "CDC-004")
    text = capsys.readouterr().out
    assert "Crossing assessment" in text and "Observed topology" in text and "Confirm pulse stability" in text
    assert "PARTIAL" in text and "PASS" in text and "REVIEW" in text


def test_crossing_filter_original_ranges_and_related_checks(capsys):
    """The selected view prints source ranges without a JSON dump or a write."""
    import pytest
    import click
    trace = {"kind": "OBSERVED_DEPENDENCY_WITNESS", "path": ["top.a", "top.b"],
             "note": "Observed witness", "locations": [{"signal": "top.b", "role": "register_assignment",
                      "file": "design/rtl/core/probe.sv", "line": 12, "end_line": 14}]}
    item = {"check": "CDC-004", "status": "REVIEW", "message": "Direct chain", "assessment": "PASS",
            "protection": "DIRECT_CHAIN", "crossing_id": "CDC-X001", "crossing_ids": ["CDC-X001"],
            "rtl_trace": trace}
    related = {"check": "CDC-002", "status": "REVIEW", "message": "Missing relationship",
               "crossing_ids": ["CDC-X001"], "rtl_trace": {"kind": "UNAVAILABLE", "path": [], "locations": [],
                     "note": "No position", "configuration_reference": ".fx/settings.json"}}
    data = {"scope": "cdc", "top": "top", "interface": "reg_iface", "technical_status": "REVIEW",
            "freshness": "CLEAN", "integrity": "VERIFIED", "upstream": "CLEAN", "report": "cdc.rpt",
            "details": {"checks": [{"id": f["check"], "name": f["message"], "status": "REVIEW", "coverage": "PARTIAL",
                                    "finding_count": 1, "findings": [f]} for f in (item, related)]}}
    before = deepcopy(data)
    render_screening(data, "debug", "CDC-X001")
    text = capsys.readouterr().out
    assert "CDC-X001 · PASS · DIRECT_CHAIN" in text
    assert "RTL design/rtl/core/probe.sv" in text and "12-14 [register_assignment] top.b" in text
    assert "top.a -> top.b" in text
    assert "CDC-002" in text and ".fx/settings.json" in text
    assert data == before
    with pytest.raises(click.ClickException, match="Unknown recorded crossing"):
        render_screening(data, "debug", "CDC-X999")


def test_crossing_filter_cli_rejects_conflicting_options(capsys):
    """The actual Click boundary rejects conflicting debug actions."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    cli = FlexSoCCLI()
    for scope in ("cdc", "rdc"):
        identifier = f"{scope.upper()}-X001"
        for options in (("--summary",), ("--show", "--json"), ("--run",)):
            assert cli([scope, *options, "--debug", identifier, "--isolated"]) == 2
            assert "select one action" in capsys.readouterr().err


def test_assessment_obligation_coverage_and_rtl_columns(capsys):
    """Keep the three dimensions visible with exact endpoint ranges."""
    trace = {"kind": "OBSERVED_DEPENDENCY_WITNESS", "path": ["top.a", "top.b"], "note": "Witness",
             "locations": [{"signal": "top.a", "role": "register_assignment", "file": "a.sv", "line": 12, "end_line": 14},
                           {"signal": "top.b", "role": "register_assignment", "file": "b.sv", "line": 20, "end_line": 22}]}
    item = {"check": "CDC-004", "status": "REVIEW", "message": "Direct chain", "assessment": "PASS",
            "protection": "DIRECT_CHAIN", "crossing_id": "CDC-X001", "obligation_status": "OPEN",
            "assessment_coverage": "OBSERVED_PATH_ONLY", "assessment_obligation": "Verify pulse stability",
            "source": {"name": "top.a", "file": "a.sv", "line": 11},
            "destination": {"name": "top.b", "file": "b.sv", "line": 19}, "rtl_trace": trace}
    checks = [{"id": "CDC-004", "name": "Crossing", "status": "REVIEW", "observation_status": "PASS",
               "coverage": "PARTIAL", "finding_count": 1, "findings": [item]},
              {"id": "CDC-007", "name": "Interstage logic", "status": "REVIEW", "observation_status": "NO_FINDING",
               "review_reason": "COVERAGE_ONLY", "coverage": "PARTIAL", "finding_count": 0, "findings": []}]
    data = {"scope": "cdc", "top": "top", "interface": "reg_iface", "technical_status": "REVIEW",
            "freshness": "CLEAN", "integrity": "VERIFIED", "upstream": "CLEAN", "report": "cdc.rpt",
            "details": {"checks": checks, "assessment_counts": {"PASS": 1}, "obligation_counts": {"OPEN": 1}}}
    render_screening(data, "show")
    output = capsys.readouterr().out
    for value in ("Verification obligations", "Source RTL", "Destination RTL", "a.sv:12-14", "b.sv:20-22",
                  "NO_FINDING", "OPEN", "OBSERVED", "PARTIAL"):
        assert value in output


def test_large_rule_debug_is_bounded(capsys):
    """Rule-level inspection must not expand thousands of full source cones."""
    findings = [{"status": "REVIEW", "message": f"Observation {i}",
                 "finding_id": f"RDC-015-F{i:03}"} for i in range(50)]
    data = {"scope": "rdc", "top": "top", "interface": "axi", "technical_status": "REVIEW",
            "freshness": "CLEAN", "integrity": "VERIFIED", "upstream": "CLEAN", "report": "rdc.rpt",
            "details": {"checks": [{"id": "RDC-015", "name": "Isolation", "status": "REVIEW",
                                    "coverage": "PARTIAL", "finding_count": 50, "findings": findings}]}}
    render_screening(data, "debug", "RDC-015")
    text = capsys.readouterr().out
    assert "10 of 50 findings" in text and "Observation 49" not in text
    assert "Full inventory" in text
    render_screening(data, "debug", "RDC-015-F049")
    assert "Observation 49" in capsys.readouterr().out
