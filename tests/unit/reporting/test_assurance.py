"""Test CDC/RDC and proof views with controlled component inputs and real readers."""
from pathlib import Path

from flexsoc.reporting.assurance import crossing_document, crossing_review, formal_document, formal_review
from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_crossing_keeps_review_and_technical_status_separate():
    """Show actual domain pairs and never turn reviewed acceptance into technical PASS."""
    finding = {"crossing_id": "CDC-X001", "source_domain": ["a", "posedge"],
               "destination_domain": ["b", "posedge"], "assessment": "REVIEW"}
    data = {"status": "REVIEW", "technical_status": "REVIEW", "integrity": "VERIFIED",
            "details": {"checks": [{"id": "CDC-004", "findings": [finding]}]},
            "review": {"status": "PASS_REVIEWED"}}
    result = crossing_document("cdc", data)
    assert result["states"]["technical_status"] == "REVIEW"
    assert result["sections"][1]["edges"][0]["detail"] == "CDC-X001"
    assert result["result"]["review"]["status"] == "PASS_REVIEWED"
    assert not crossing_document("cdc", {**data, "integrity": "CORRUPT"})["sections"][1]["edges"]


def test_formal_keeps_proof_modes_and_evidence():
    """Exclude untrusted property rows and retain exact recorded eligibility."""
    record = {"interface": "tlul", "target": "ip", "mode": "bmc",
              "evidence": "STALE", "properties": [{"hierarchy": "p_A", "status": "PROVEN"}]}
    data = {"status": "RECORDED", "acceptance": "NOT_ELIGIBLE", "qualification": "NOT_EVALUATED",
            "records": [record, {**record, "evidence": "INVALID"}]}
    result = formal_document(data, "tlul")
    rows = result["sections"][3]["rows"]
    assert len(rows) == 1 and rows[0]["mode"] == "bmc" and rows[0]["evidence"] == "STALE"
    assert result["states"]["acceptance"] == "NOT_ELIGIBLE"


def test_assurance_readers_on_unrun_workspace(tmp_path):
    """Read missing observations without generating graph, proof or review artifacts."""
    workspace = tmp_path / "ws"
    assert FlexSoCCLI()(["config", "--init", "--name", "probe", "--ws", str(workspace), "--isolated"]) == 0
    before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    for scope in ("cdc", "rdc"):
        doc = crossing_review(scope, workspace, Path.cwd(), "tlul")
        assert doc["states"]["technical_status"] == "NOT_RUN"
    doc = formal_review(workspace, Path.cwd(), "tlul")
    assert doc["states"]["status"] == "NOT_RUN"
    assert before == {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
