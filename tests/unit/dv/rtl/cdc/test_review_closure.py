"""Exercise review decisions against sealed synthetic technical records, not EDA claims."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace

import pytest

from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.rtl.crossing.review import inspect_reviews, update_reviews
from flexsoc.tasks.dv.rtl.cdc.cdc import CdcRequest
from flexsoc.tasks.dv.rtl.rdc.rdc import RdcRequest
from flexsoc.interfaces.cli.dv.rtl.crossing_output import render_screening


@pytest.fixture(params=[("cdc", CdcRequest), ("rdc", RdcRequest)])
def record(tmp_path, request):
    """Seal a minimal test record containing each independent review dimension."""
    scope, request_type = request.param
    prefix = scope.upper()
    stage = f"dv/rtl/{scope}/reg_iface"
    folder = tmp_path / stage
    folder.mkdir(parents=True)
    source = tmp_path / "source.sv"
    source.write_text("// Input to a synthetic lifecycle record\n")
    summary = folder / "summary.json"
    trace = {"kind": "ASSOCIATED_LOCATIONS", "path": [], "note": "Test reference", "locations": [
        {"file": "source.sv", "line": 1, "end_line": 1, "role": "register_assignment", "signal": "top.q"}]}
    data = {"technical_status": "REVIEW", "limitations": ["Opaque expression at top.q"], "checks": [
        {"id": f"{prefix}-004", "name": "Crossing", "status": "REVIEW", "coverage": "PARTIAL", "finding_count": 2,
         "findings": [{"status": "REVIEW", "message": "Unknown protection", "assessment": "REVIEW",
                       "crossing_id": f"{prefix}-X001", "obligation_status": "OPEN", "assessment_obligation": "Check protocol",
                       "assessment_coverage": "OBSERVED_PATH_ONLY", "rtl_trace": trace},
                      {"status": "REVIEW", "message": "Direct chain", "assessment": "PASS",
                       "crossing_id": f"{prefix}-X002", "obligation_status": "OPEN", "assessment_obligation": "Check timing",
                       "assessment_coverage": "OBSERVED_PATH_ONLY", "rtl_trace": trace}]},
        {"id": f"{prefix}-005", "name": "Another check", "status": "REVIEW", "coverage": "PARTIAL", "finding_count": 1,
         "findings": [{"status": "REVIEW", "message": "Grouped observation", "crossing_ids": [f"{prefix}-X001", f"{prefix}-X002"], "rtl_trace": trace}]},
        {"id": f"{prefix}-017", "name": "Optional intent", "status": "NOT_RUN", "coverage": "NOT_RUN", "finding_count": 0, "findings": []}]}

    def seal():
        """Publish the synthetic result with the real generic Evidence writer."""
        summary.write_text(json.dumps(data, sort_keys=True))
        EvidenceTask(EvidenceRequest(tmp_path, "record", stage, {"source.sv": source},
                                    {summary.relative_to(tmp_path).as_posix(): summary})).run()

    def inspect():
        """Read technical bytes and actual Evidence state, then overlay the ledger."""
        entry = EvidenceStore(tmp_path).inspect_one(stage)
        raw = summary.read_bytes()
        details = json.loads(raw)
        result = {"action": "review", "scope": scope, "interface": "reg_iface", "top": "top",
                  "technical_status": details["technical_status"], "freshness": entry.freshness,
                  "integrity": entry.integrity, "upstream": "CLEAN", "summary": summary, "report": None,
                  "details": details}
        result["review"] = inspect_reviews(tmp_path, stage, result, hashlib.sha256(raw).hexdigest())
        return result

    def decide(target, dimension="all", decision="accept", reason="Test-only verification"):
        """Send the same typed decision used by the public Task."""
        typed = request_type(action=decision, selector=f"{dimension}:{target}",
                             reviewer="test reviewer", message=reason, reference="test record")
        return update_reviews(typed, SimpleNamespace(run_dir=tmp_path), stage, inspect)

    seal()
    return SimpleNamespace(prefix=prefix, stage=stage, folder=folder, source=source, summary=summary,
                           data=data, seal=seal, inspect=inspect, decide=decide)


def test_independent_dimensions_and_bulk(record, capsys):
    """Accept only the selected dimensions and preserve automatic results and technical bytes."""
    before = record.summary.read_bytes()
    result = record.inspect()
    assert result["review"]["status"] == "OPEN"
    assert not (record.folder / "reviews.json").exists()
    crossing = f"{record.prefix}-X001"
    result = record.decide(crossing, "assessment")
    targets = {t["key"]: t for t in result["review"]["targets"]}
    assert targets[f"assessment:{crossing}"]["status"] == "PASS_REVIEWED"
    assert targets[f"obligations:{crossing}"]["status"] == "OPEN"
    assert targets[f"coverage:{crossing}"]["status"] == "OPEN"
    # A crossing review cannot accept a grouped finding shared with other crossings.
    assert targets[f"assessment:{record.prefix}-005-F001"]["status"] == "OPEN"
    result = record.decide("all", "coverage")
    assert result["review"]["dimensions"]["coverage"] == "PASS_REVIEWED"
    assert result["review"]["status"] == "OPEN"
    assert result["details"]["checks"][0]["coverage"] == "PARTIAL"
    assert result["details"]["checks"][-1]["coverage"] == "NOT_RUN"
    result = record.decide("all")
    assert result["review"]["status"] == "PASS_REVIEWED"
    assert result["technical_status"] == "REVIEW"
    assert result["review"]["ledger_state"] == "VERIFIED"
    assert all(state == "PASS_REVIEWED" for state in result["review"]["dimensions"].values())
    assert record.summary.read_bytes() == before
    assert len(result["review"]["history"]) == 3
    assert result["review"]["history"][0]["observations"][0]["rtl_trace"]["locations"][0]["file"] == "source.sv"
    render_screening(result, "debug", f"assessment:{crossing}")
    output = capsys.readouterr().out
    for text in ("Engineering review closure", "PASS_REVIEWED", "REVIEWED", "RTL references", "source.sv:1", "test reviewer"):
        assert text in output
    result = record.decide(crossing, "coverage", "revoke")
    assert result["review"]["status"] == "OPEN"
    assert result["review"]["dimensions"]["coverage"] == "OPEN"
    assert result["review"]["dimensions"]["assessment"] == "PASS_REVIEWED"
    assert len(result["review"]["history"]) == 4
    assert record.summary.read_bytes() == before


def test_failure_never_accepted(record):
    """A bulk acceptance cannot override a genuine structural violation."""
    item = record.data["checks"][0]["findings"][0]
    item.update(assessment="FAIL", status="FAIL", obligation_status="CORRECTION_REQUIRED")
    record.data["checks"][0]["status"] = record.data["technical_status"] = "FAIL"
    record.seal()
    with pytest.raises(ValueError, match="no eligible"):
        record.decide(item["crossing_id"], "assessment")
    result = record.decide("all")
    assert result["review"]["status"] == result["technical_status"] == "FAIL"
    assert result["review"]["dimensions"]["assessment"] == "FAIL"
    assert result["review"]["dimensions"]["obligations"] == "FAIL"
    assert result["review"]["dimensions"]["coverage"] == "PASS_REVIEWED"
    assert not any(t["blocked"] and "decision" in t for t in result["review"]["targets"])


def test_stale_snapshot_and_reapproval(record):
    """Do not transfer acceptance to a changed input even when the report bytes are identical."""
    first = record.decide("all")
    original_summary = record.summary.read_bytes()
    record.source.write_text("// Changed input, same observed result\n")
    stale = record.inspect()
    assert stale["review"]["status"] == stale["review"]["ledger_state"] == "STALE"
    with pytest.raises(ValueError, match="CLEAN, VERIFIED"):
        record.decide("all")
    record.seal()
    assert record.summary.read_bytes() == original_summary
    new = record.inspect()
    assert new["review"]["status"] == "OPEN" and new["review"]["ledger_state"] == "STALE"
    assert new["review"]["snapshot"] != first["review"]["snapshot"]
    assert len(new["review"]["history"]) == 1
    new = record.decide("all", "coverage")
    assert new["review"]["dimensions"]["coverage"] == "PASS_REVIEWED"
    assert new["review"]["dimensions"]["assessment"] == "OPEN"
    assert len(new["review"]["history"]) == 2


def test_tampering_and_missing_metadata(record):
    """Reject blank reasons and never trust or overwrite an unsealed approval."""
    with pytest.raises(ValueError, match="reason"):
        record.decide("all", reason=" ")
    assert not (record.folder / "reviews.json").exists()
    record.decide("all")
    ledger = record.folder / "reviews.json"
    ledger.write_text(ledger.read_text() + "\n")
    before = ledger.read_bytes()
    result = record.inspect()
    assert result["review"]["ledger_state"] == "CORRUPT"
    assert result["review"]["status"] == "INVALID"
    with pytest.raises(ValueError, match="intact ledger"):
        record.decide("all")
    assert ledger.read_bytes() == before


def test_identical_result_and_readonly(record):
    """A read-only view and an exactly identical analysis do not rewrite decisions."""
    record.decide("all")
    before = {p: p.read_bytes() for p in record.folder.iterdir() if p.is_file()}
    record.inspect()
    assert {p: p.read_bytes() for p in before} == before
    record.seal()
    assert record.inspect()["review"]["status"] == "PASS_REVIEWED"


def test_individual_finding_messages(record):
    """Use separate finding IDs and preserve independently justified decisions."""
    first, second = record.data["checks"][0]["findings"]
    first["finding_id"] = f"{record.prefix}-004-F001"
    second["finding_id"] = f"{record.prefix}-004-F002"
    record.seal()
    result = record.decide(first["finding_id"], reason="First finding justification")
    targets = result["review"]["targets"]
    assert all(t["status"] == "PASS_REVIEWED" for t in targets if t["finding_id"] == first["finding_id"])
    assert all(t["status"] == "OPEN" for t in targets if t["finding_id"] == second["finding_id"])
    result = record.decide(second["finding_id"], reason="Second finding justification")
    messages = {t["finding_id"]: t["decision"]["reason"] for t in result["review"]["targets"] if "decision" in t}
    assert messages[first["finding_id"]] == "First finding justification"
    assert messages[second["finding_id"]] == "Second finding justification"
    assert len(result["review"]["history"]) == 2
    result = record.decide(first["finding_id"], decision="revoke")
    assert all(t["status"] == "OPEN" for t in result["review"]["targets"] if t["finding_id"] == first["finding_id"])
    assert all(t["status"] == "PASS_REVIEWED" for t in result["review"]["targets"] if t["finding_id"] == second["finding_id"])


def test_compact_ledger_preserves_history_and_legacy_read(record):
    """Deduplicate exact traces without dropping historical engineering decisions."""
    first = record.decide("all", "coverage")
    history = deepcopy(first["review"]["history"])
    ledger = record.folder / "reviews.json"
    packed = json.loads(ledger.read_text())
    assert packed["schema"] == 3
    assert len(packed["references"]["traces"]) < sum(len(e["observations"]) for e in packed["events"])
    # The same verified historical observations remain readable in schema 1.
    legacy = {"schema": 1, "events": history}
    ledger.write_text(json.dumps(legacy))
    run = record.source.parent
    snapshot = first["review"]["snapshot"]
    EvidenceTask(EvidenceRequest(run, "record", record.stage + "/reviews",
                 {key: run / key for key in snapshot},
                 {ledger.relative_to(run).as_posix(): ledger})).run()
    assert record.inspect()["review"]["history"] == history
    updated = record.decide("all", "assessment")
    assert updated["review"]["history"][0] == history[0]
    assert json.loads(ledger.read_text())["schema"] == 3


def test_bad_compact_trace_reference_is_rejected(record):
    """A malformed reference is invalid even with a freshly sealed ledger."""
    first = record.decide("all", "coverage")
    ledger = record.folder / "reviews.json"
    data = json.loads(ledger.read_text())
    row = data["events"][0]["observations"][0]
    row["rtl_trace"] = len(data["references"]["traces"])
    ledger.write_text(json.dumps(data))
    run = record.source.parent
    EvidenceTask(EvidenceRequest(run, "record", record.stage + "/reviews",
                 {key: run / key for key in first["review"]["snapshot"]},
                 {ledger.relative_to(run).as_posix(): ledger})).run()
    assert record.inspect()["review"]["ledger_state"] == "CORRUPT"
