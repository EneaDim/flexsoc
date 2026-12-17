"""Exercise isolated inputs, comparison policies and offline report generation."""
import json
from pathlib import Path

import pytest

from flexsoc.exploration.report import mapped_hierarchy, pareto, power_scenario, summarize_trial, write_report
from flexsoc.exploration.synthesis import copy_snapshot, main
from flexsoc.tasks.core.evidence.store import EvidenceStore


def recorded(status, details):
    """Construct controlled public-result inputs for policy tests, not EDA evidence."""
    return {"status": status, "authored": "CLEAN", "freshness": "CLEAN",
            "integrity": "VERIFIED", "details": details}


def candidate(profile, area, slack, watts):
    """Supply known scalar policy-test inputs, including a separate advisory hold result."""
    setup = {"status": "PASS" if slack >= 0 else "FAIL", "worst_slack_ns": slack,
             "wns": min(0, slack), "tns": min(0, slack), "violating_endpoints": int(slack < 0)}
    hold = {"status": "REVIEW", "worst_slack_ns": -0.5, "wns": -0.5, "tns": -1.0,
            "violating_endpoints": 2}
    return {"syn": recorded("GENERATED", {"qor_metrics": {"profile": profile, "coverage": "COMPLETE",
                "cell_area": area, "cell_count": 100, "area_unit": "Liberty"}}),
            "sta": recorded("REVIEW" if slack >= 0 else "FAIL", {"corners": {"typical": {
                "constraint_ok": 1, "modes": {"setup": setup, "hold": hold}}}}),
            "power": {"vectorless": recorded("GENERATED", {"activity_source": "primary_input_assumption",
                "activity": .1, "duty": .5, "corner": "typical", "internal_w": watts / 2,
                "switching_w": watts / 4, "leakage_w": watts / 4, "total_w": watts})}}


def test_pareto_excludes_failed_and_dominated_candidates():
    """Compare only feasible, complete results with identical power context."""
    points = [summarize_trial(p, candidate(p, a, s, w), ("typical",)) for p, a, s, w in (
        ("area3", 100, 4, .01), ("area4", 90, 2, .008), ("area5", 110, 1, .02),
        ("delay0", 50, -1, .001))]
    assert pareto(points, "vectorless") == {"area3", "area4"}
    assert points[0]["feasible"] and points[0]["hold_ws_ns"] < 0
    assert not points[-1]["feasible"] and points[-1]["setup_status"] == "FAIL"
    points[2]["power_scenarios"]["vectorless"]["valid"] = False
    assert pareto(points, "missing-scenario") == set()


def test_incomplete_corners_and_stale_power_are_not_promoted():
    """Never interpret missing or stale data as a zero-cost candidate."""
    results = candidate("area3", 100, 4, .01)
    results["power"]["vectorless"]["freshness"] = "STALE"
    row = summarize_trial("area3", results, ("typical", "slow"))
    assert not row["feasible"] and row["setup_ws_ns"] is None
    assert not row["power_scenarios"]["vectorless"]["valid"]
    assert row["power_scenarios"]["vectorless"]["total_w"] is None
    assert pareto([row], "vectorless") == set()


def test_activity_scenarios_preserve_separate_identity():
    """Keep workload metadata separate from vectorless assumptions."""
    base = candidate("area3", 100, 4, .01)["power"]["vectorless"]
    values = {**base["details"], "activity_source": "gate_vcd", "workload": "tracking",
              "activity_scope": "tb.dut", "activity_sha256": "a" * 64,
              "netlist_sha256": "b" * 64, "trace_window": {"duration_s": 1e-6}, "annotated_percent": 95.0}
    scenario = power_scenario(recorded("GENERATED", values), "tracking")
    assert scenario["id"] == "tracking" and scenario["kind"] == "gate_vcd"
    assert scenario["activity_scope"] == "tb.dut" and scenario["annotated_percent"] == 95.0
    assert scenario["activity_sha256"] != scenario["netlist_sha256"]
    assert scenario["valid"]
    values.pop("netlist_sha256")
    assert not power_scenario(recorded("GENERATED", values), "tracking")["valid"]


def test_hierarchy_uses_exact_leaves_and_bounded_path_samples(tmp_path):
    """Expand repeated mapped modules and expose missing leaf-power coverage."""
    liberty = tmp_path / "cells.lib"
    liberty.write_text('library (test) { cell (BUF) { area : 1.5; } cell (FF) { area : 2; ff (IQ, IQN) {} } }')
    leaf = {"cells": {"a": {"type": "BUF"}, "b": {"type": "FF"}}}
    doc = {"modules": {"top": {"cells": {"left": {"type": "sub"}, "right": {"type": "sub"}}}, "sub": leaf}}
    watts = {"internal_w": .001, "switching_w": .002, "leakage_w": .003, "total_w": .006}
    timing = {"typical": {"modes": {"setup": {"paths": [{"endpoint": "left/b/D", "slack_ns": 1.2},
                                                            {"endpoint": "right/b/D", "slack_ns": -1.0}]}}}}
    hierarchy = mapped_hierarchy(doc, "top", liberty, {"vectorless": {"left/a": watts, "right/a": watts}}, timing)
    assert not hierarchy["flat"] and hierarchy["root"]["area"] == 7
    left, right = hierarchy["root"]["children"]
    assert left["power_scenarios"]["vectorless"]["matched_leaves"] == 1
    assert left["power_scenarios"]["vectorless"]["leaf_count"] == 2
    assert right["sampled_timing"]["typical"]["setup"]["sample_worst_slack_ns"] == -1.0
    flat = mapped_hierarchy({"modules": {"sub": leaf}}, "sub", liberty, {}, {})
    assert flat["flat"] and flat["root"]["area"] == 3.5


def test_snapshot_never_overwrites_or_copies_unrelated_data(tmp_path):
    """Copy byte-identical accepted inputs, preserving source and rejecting changed bytes."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "rtl.sv").write_text("module top; endmodule\n")
    (source / "unrelated.vcd").write_text("unrelated")
    inventory = {"rtl.sv": EvidenceStore.sha256(source / "rtl.sv")}
    out = tmp_path / "trial"
    copy_snapshot(source, out, inventory, (Path("include"),))
    assert (out / "rtl.sv").read_bytes() == (source / "rtl.sv").read_bytes()
    assert (out / "include").is_dir() and not (out / "unrelated.vcd").exists()
    with pytest.raises(FileExistsError):
        copy_snapshot(source, out, inventory, ())
    (source / "rtl.sv").write_text("changed")
    with pytest.raises(ValueError, match="source changed"):
        copy_snapshot(source, tmp_path / "second", inventory, ())
    (source / "alias.sv").symlink_to(source / "rtl.sv")
    with pytest.raises(ValueError, match="unsafe"):
        copy_snapshot(source, tmp_path / "third", {"alias.sv": inventory["rtl.sv"]}, ())


def test_offline_report_escapes_payload_and_preserves_json(tmp_path):
    """Render actual HTML and prevent untrusted source metadata from closing its JSON tag."""
    row = summarize_trial("area3", candidate("area3", 100, 4, .01), ("typical",))
    report = {"schema": 1, "source": "</script><script>alert(1)</script>", "trials": [row],
              "power_scenarios": [{"id": "vectorless", "kind": "primary_input_assumption"}]}
    write_report(tmp_path, report)
    html = (tmp_path / "index.html").read_text()
    assert "--orange: #ff9b3d" in html and "--blue: #64c9ff" in html
    assert "</script><script>alert(1)" not in html and "\\u003c/script" in html
    data = json.loads((tmp_path / "report.json").read_text())
    assert data["source"] == report["source"] and data["pareto_by_scenario"]["vectorless"] == ["area3"]


def test_explorer_help_and_reject_output_inside_workspace(tmp_path, capsys):
    """Expose actual supported profile selection and reject source mutation."""
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0 and "nf1" in capsys.readouterr().out
    source = tmp_path / "source"
    source.mkdir()
    assert main(["--workspace", str(source), "--output", str(source / "nested"), "--itf", "tlul"]) == 2
    assert not (source / "nested").exists()


def test_select_candidate_requires_current_matching_results(tmp_path, monkeypatch):
    """Check selection policy at the public inspection boundary without running EDA."""
    from flexsoc.exploration import handoff
    from types import SimpleNamespace

    profile = "area8"
    results = candidate(profile, 100, 4, .01)
    results["syn"]["stage"] = "syn/tlul"
    results["sta"]["stage"] = "signoff/post_syn/tlul/sta"
    results["power"]["vectorless"]["stage"] = "signoff/post_syn/tlul/power_estimate"
    row = summarize_trial(profile, results, ("typical",))
    trial = tmp_path / "trials" / profile
    trial.mkdir(parents=True)
    (trial / "trial.json").write_text(json.dumps(results))
    report = {"schema": 1, "interface": "tlul", "profiles": [profile],
              "timing_corners": ["typical"], "trials": [row]}
    (tmp_path / "report.json").write_text(json.dumps(report))
    requests = []

    def api(result):
        """Return a controlled inspector and capture its exact request."""
        def execute(request):
            """Observe an explicit read-only action."""
            requests.append(request)
            return SimpleNamespace(as_dict=lambda: result)
        return lambda: SimpleNamespace(execute=execute)

    for name, result in (("SynAPI", results["syn"]), ("StaAPI", results["sta"]),
                         ("PowerEstimateAPI", results["power"]["vectorless"])):
        monkeypatch.setattr(handoff, name, api(result))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    assert handoff.select_candidate(tmp_path, profile, Path.cwd()) == trial
    assert len(requests) == 3 and all(r.action == "show" and r.run_dir == trial for r in requests)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.json")} == before
    results["sta"]["freshness"] = "STALE"
    with pytest.raises(ValueError, match="no longer matches"):
        handoff.select_candidate(tmp_path, profile, Path.cwd())
    results["sta"]["freshness"] = "CLEAN"
    row["area"] = 1
    (tmp_path / "report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="snapshot metric differs"):
        handoff.select_candidate(tmp_path, profile, Path.cwd())
    row["feasible"] = False
    (tmp_path / "report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="no complete setup-feasible"):
        handoff.select_candidate(tmp_path, profile, Path.cwd())


def test_refresh_preserves_json_and_trial_files(tmp_path):
    """Regenerate only offline HTML, rejecting unsafe output paths."""
    from flexsoc.exploration.report import render_snapshot

    report = {"schema": 1, "trials": [], "power_scenarios": []}
    write_report(tmp_path, report)
    trial = tmp_path / "trial.json"
    trial.write_text("unmodified")
    before = (tmp_path / "report.json").read_bytes()
    (tmp_path / "index.html").write_text("old report")
    render_snapshot(tmp_path)
    html = (tmp_path / "index.html").read_text()
    assert 'id="zoomIn"' in html and 'id="candidateSelect"' in html
    assert before == (tmp_path / "report.json").read_bytes() and trial.read_text() == "unmodified"
    (tmp_path / "index.html").unlink()
    (tmp_path / "index.html").symlink_to(trial)
    with pytest.raises(ValueError, match="unsafe"):
        render_snapshot(tmp_path)
    assert trial.read_text() == "unmodified"
