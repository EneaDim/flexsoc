"""Test ASIC report semantics without replacing native tools with simulated success."""
from pathlib import Path

import pytest
from flexsoc.reporting.asic import asic_review, power_document, sealed_output, syn_review, timing_document
from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_sta_keeps_mode_and_corner_metrics_and_sample_size():
    """Retain timing failure and advisory hold while exposing historical values."""
    data = {"integrity": "VERIFIED", "status": "FAIL", "freshness": "STALE", "details": {"corners": {
        "typical": {"modes": {"setup": {"status": "FAIL", "worst_slack_ns": -2, "tns": -4,
            "violating_endpoints": 2, "paths": [{"endpoint": "a/D", "slack_ns": -2}]},
            "hold": {"status": "REVIEW", "worst_slack_ns": -0.5}}}}}}
    result = timing_document(data, "post_syn")
    assert result["states"]["status"] == "FAIL" and result["states"]["freshness"] == "STALE"
    assert result["sections"][0]["rows"][0]["tns_ns"] == -4
    assert result["sections"][2]["rows"][0]["corner"] == "typical"
    assert not timing_document({**data, "integrity": "CORRUPT"}, "post_syn")["sections"][0]["rows"]


def test_power_retains_signed_model_contribution():
    """Do not clip negative per-cell values or conflate vectorless and workload power."""
    data = {"integrity": "VERIFIED", "details": {"activity_source": "primary_input_assumption", "total_w": 0.001}}
    result = power_document(data, "post_syn", {"leaf": {"internal_w": -0.0001, "total_w": -0.00001}})
    assert result["sections"][2]["rows"][0]["total_w"] < 0
    assert result["stage"] == "power_estimate"


def test_asic_readers_missing_results_do_not_create_artifacts(tmp_path):
    """Exercise actual public APIs with no PDK, native tools or recorded attempts."""
    workspace = tmp_path / "ws"
    assert FlexSoCCLI()(["config", "--init", "--name", "probe", "--ws", str(workspace), "--isolated"]) == 0
    before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    assert syn_review(workspace, Path.cwd(), "tlul")["states"]["status"] == "NOT_RUN"
    for kind in ("sta", "power_estimate"):
        assert asic_review(kind, workspace, Path.cwd(), "tlul", "post_syn")["states"]["status"] == "NOT_RUN"
    with pytest.raises(ValueError, match="not a verified"):
        sealed_output(workspace, {"stage": "syn/tlul"}, "unrecorded.rpt")
    assert before == {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}


def test_sta_report_preserves_native_and_effective_constraint_review():
    """Expose the native failure bit alongside the accepted advisory classification."""
    corner = {"constraint_review_ok": 0, "constraint_review_status": "ADVISORY",
              "exempt_input_delay_ports": ["rst_ni"]}
    data = {"integrity": "VERIFIED", "status": "PASS", "freshness": "CLEAN",
            "details": {"corners": {"typical": corner}}}
    row = timing_document(data, "post_syn")["sections"][1]["rows"][0]
    assert row["constraint_review_ok"] == 0
    assert row["constraint_review_status"] == "ADVISORY"
    assert row["exempt_input_delay_ports"] == ["rst_ni"]
