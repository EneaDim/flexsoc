"""Exercise workload and historical PPA reporting boundaries."""
import json
from pathlib import Path

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.reporting.workloads import fusion_document, ppa_review, workload_review


def test_fusion_preserves_recorded_matches():
    """Expose exact recorded matches without inventing path energy."""
    result = fusion_document({"integrity": "VERIFIED", "details": {"paths": [
        {"endpoint": "a/D", "matched_instance_power_w": 0.001}], "match_percent": 80}}, "post_syn", "smoke")
    assert result["sections"][1]["rows"][0]["matched_instance_power_w"] == 0.001
    assert result["context"]["workload"] == "smoke"


def test_ppa_snapshot_keeps_scenarios_separate(tmp_path):
    """Use recorded membership and do not claim fresh evidence."""
    path = tmp_path / "report.json"
    data = {"schema": 1, "source": str(tmp_path), "interface": "tlul", "trials": [{"profile": "area3",
        "power_scenarios": {"vectorless": {"total_w": 0.001}, "smoke": {"total_w": 0.002}}}],
        "power_scenarios": [{"id": "vectorless"}, {"id": "smoke"}], "pareto_by_scenario": {"vectorless": ["area3"]}}
    path.write_text(json.dumps(data))
    document = ppa_review(path, tmp_path, "tlul")
    assert document["states"] == {"status": "HISTORICAL", "integrity": "UNVERIFIED"}
    assert document["sections"][1]["rows"][0]["recorded_pareto"]
    assert document["sections"][2]["rows"][0]["total_w"] == 0.002
    with pytest.raises(ValueError, match="scope mismatch"):
        ppa_review(path, tmp_path, "reg_iface")


def test_workload_readers_are_read_only(tmp_path):
    """Exercise real public API missing-result paths without native tools."""
    workspace = tmp_path / "ws"
    assert FlexSoCCLI()(["config", "--init", "--name", "probe", "--ws", str(workspace), "--isolated"]) == 0
    before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    for kind in ("power_analysis", "fusion"):
        doc = workload_review(kind, workspace, Path.cwd(), "tlul", "post_syn", "smoke")
        assert doc["states"]["status"] == "NOT_RUN"
    assert before == {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
