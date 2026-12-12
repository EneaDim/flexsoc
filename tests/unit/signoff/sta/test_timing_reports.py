"""Validate timing parsers and native Tcl contracts without claiming tool runs."""
from pathlib import Path
import pytest
from flexsoc.tasks.signoff.opensta import context
from flexsoc.tasks.signoff.sta.sta import constraint_review, corner_metrics, native_paths, summarize_timing, timing_metrics
from flexsoc.templates.engine import templates


def metrics_text(mode="setup", slack=-0.5, count=12):
    """Construct an isolated parser input with native timing summary labels."""
    delay = "max" if mode == "setup" else "min"
    return (f"worst slack {delay} {slack}\nwns {delay} {min(slack, 0)}\n"
            f"tns {delay} {min(slack * count, 0)}\nviolating_endpoints={count}\n")



def paths(mode="setup", slack=-0.5):
    """Provide one bounded path using the native JSON contract and SI units."""
    return native_paths({"checks": [{"startpoint": "u/Q", "endpoint": "v/D", "path_group": "clk",
                         "path_type": "max" if mode == "setup" else "min", "type": mode,
                         "source_clock": "clk", "target_clock": "clk", "slack": slack * 1e-9}]}, mode)



@pytest.mark.parametrize("stage,mode,status", (("post_syn", "setup", "FAIL"),
    ("post_syn", "hold", "ADVISORY"), ("post_impl", "setup", "FAIL"), ("post_impl", "hold", "FAIL")))
def test_timing_violation(stage, mode, status):
    """Distinguish pre-CTS hold from gating checks and use global endpoint count."""
    result = timing_metrics(metrics_text(mode), stage, mode, {"constraint_ok": 1}, paths(mode))
    assert result["status"] == status
    assert result["violating_endpoints"] == 12 and result["reported_paths"] == 1



def test_timing_positive_and_unconstrained():
    """Preserve positive worst slack and reject incomplete timing constraints."""
    text = metrics_text(slack=1.5, count=0)
    result = timing_metrics(text, "post_syn", "setup", {"constraint_ok": 1}, paths(slack=1.5))
    assert result["status"] == "PASS" and result["worst_slack_ns"] == 1.5
    assert result["wns"] == 0 and result["paths"][0]["slack_ns"] == pytest.approx(1.5)
    assert timing_metrics(text, "post_impl", "setup", {"constraint_ok": 0}, paths(slack=1.5))["status"] == "FAIL"
    with pytest.raises(ValueError, match="unique wns"):
        timing_metrics("tns max 0\n", "post_syn", "setup", {"constraint_ok": 1}, [])



def test_no_paths_is_not_pass():
    """Represent missing constrained paths as N/A, not infinite positive slack."""
    result = timing_metrics("worst slack max INF\nwns max 0\ntns max 0\nviolating_endpoints=0\n",
                            "post_syn", "setup", {"constraint_ok": 1}, [])
    assert result["status"] == "REVIEW" and result["worst_slack_ns"] is None
    with pytest.raises(ValueError, match="without a reported path"):
        timing_metrics(metrics_text(), "post_syn", "setup", {"constraint_ok": 1}, [])



def test_native_counter_and_path_validation():
    """Reject absent counters, malformed JSON and mixed delay senses."""
    text = ("constraint_ok=1\nconstraint_review_ok=0\nclock_count=2\ntiming_endpoints=38\n"
            "max_slew_violations=0\nmax_capacitance_violations=1\nmax_fanout_violations=0\n")
    assert corner_metrics(text)["timing_endpoints"] == 38
    with pytest.raises(ValueError, match="max_fanout"):
        corner_metrics(text.replace("max_fanout_violations=0\n", ""))
    with pytest.raises(ValueError, match="check type"):
        native_paths({"checks": [{"path_type": "min"}]}, "setup")
    with pytest.raises(ValueError, match="path JSON"):
        native_paths({}, "setup")



def test_multicorner_qor(tmp_path):
    """Retain distinct corner outcomes; never add counts across repeated views."""
    corners = {}
    for name, slack in (("typical", 1.0), ("slow", -0.5)):
        modes = {mode: timing_metrics(metrics_text(mode, slack, 12 if slack < 0 else 0), "post_syn", mode,
                                      {"constraint_ok": 1}, paths(mode, slack)) for mode in ("setup", "hold")}
        corners[name] = {"status": modes["setup"]["status"], "modes": modes}
        for row in modes.values():
            row["corner"] = name
    summary = summarize_timing(tmp_path, corners)
    assert summary["status"] == "FAIL" and summary["modes"]["setup"]["corner"] == "slow"
    assert summary["modes"]["hold"]["status"] == "ADVISORY"
    assert summary["modes"]["setup"]["max_violating_endpoints"] == 12
    assert (tmp_path / "qor.json").is_file() and (tmp_path / "summary.rpt").is_file()
    summary = summarize_timing(tmp_path, {**corners, "fast": {"status": "FAIL", "reason": "native failure"}})
    assert summary["status"] == "FAIL" and summary["modes"]["setup"]["status"] == "FAIL"



def test_sta_default_path_budget(tmp_path):
    """Bound detailed paths without removing summary or constraint checks."""
    ctx = context(tmp_path, "demo", "post_syn", Path("/tech/lib.lib"), Path("/run/top.v"),
                  Path("/run/top.sdc"), None, "typical", "setup")
    script = templates.render("signoff/sta/sta.tcl.j2", **ctx)
    assert "set endpoint_group_limit 10" in script
    assert "set endpoint_path_limit 1" in script
    assert script.count("-group_path_count $endpoint_group_limit") == 1
    assert "foreach {check delay_type} {setup max hold min}" in script
    assert "-slack_max" not in script and "sta::endpoint_violation_count" in script
    assert "-format json" in script and "report_worst_slack" in script
    for command in ("report_wns", "report_tns", "check_setup", "report_check_types"):
        assert command in script
    assert "write_sdf" not in script



def test_timing_comparison_requires_current_matching_corners():
    """Compare only current, constrained records; no missing-to-zero conversion."""
    from flexsoc.tasks.signoff.sta.sta import timing_comparison
    first = {"freshness": "CLEAN", "integrity": "VERIFIED", "corners": {"typical": {
        "top": "demo", "pdk": "sky130", "constraint_ok": 1,
        "modes": {"setup": {"worst_slack_ns": -0.5, "tns": -2, "violating_endpoints": 3}}}}}
    second = {**first, "corners": {"typical": {**first["corners"]["typical"],
        "modes": {"setup": {"worst_slack_ns": 0.1, "tns": 0, "violating_endpoints": 0}}}}}
    result = timing_comparison(first, second)
    assert result["status"] == "AVAILABLE" and len(result["rows"]) == 3
    assert result["rows"][0]["delta"] == pytest.approx(0.6)
    assert timing_comparison(first, {**second, "freshness": "STALE"})["status"] == "UNAVAILABLE"
    second["corners"]["typical"]["pdk"] = "ihp-sg13g2"
    assert timing_comparison(first, second)["rows"] == []


@pytest.mark.parametrize("stage,setup,hold,review_ok,electrical,expected", (
    ("post_syn", 2.0, -0.5, 1, 0, "PASS"),
    ("post_syn", 2.0, -0.5, 0, 0, "ADVISORY_PASS"),
    ("post_impl", 2.0, 0.1, 0, 0, "ADVISORY_PASS"),
    ("post_impl", 2.0, -0.5, 0, 0, "ADVISORY_FAIL"),
    ("post_syn", 2.0, -0.5, 0, 0, "REVIEW"),
    ("post_syn", 2.0, -0.5, 1, 1, "REVIEW"),
    ("post_syn", -0.5, -0.5, 1, 0, "FAIL"),
    ("post_impl", 2.0, -0.5, 1, 0, "FAIL"),
    ("post_impl", 2.0, 0.1, 1, 0, "PASS"),
    ("post_impl", 2.0, 0.1, 1, 1, "FAIL"),
))
def test_corner_and_aggregate_policy(tmp_path, monkeypatch, stage, setup, hold, review_ok,
                                     electrical, expected):
    """Exercise the parser and aggregate policy with controlled native report inputs."""
    import json
    from flexsoc.tasks.signoff.sta import sta

    def write_reports(work, *args):
        """Provide report fixtures without claiming a native tool run."""
        work.mkdir(parents=True, exist_ok=True)
        (work / "metrics.rpt").write_text(
            f"constraint_ok=1\nconstraint_review_ok={review_ok}\nclock_count=1\n"
            f"timing_endpoints=30\nmax_slew_violations={electrical}\n"
            "max_capacitance_violations=0\nmax_fanout_violations=0\n")
        for name in ("checks", "clocks", "electrical", "parasitics"):
            (work / f"{name}.rpt").write_text("controlled parser input\n")
        if expected.startswith("ADVISORY_"):
            (work / "checks.rpt").write_text(" time 1ns\nWarning: There is 1 input port missing set_input_delay.\n  rst_ni\n")
        for mode, slack in (("setup", setup), ("hold", hold)):
            (work / f"{mode}.rpt").write_text(metrics_text(mode, slack, 12 if slack < 0 else 0))
            (work / f"{mode}_paths.json").write_text(json.dumps({"checks": [{
                "startpoint": "u/Q", "endpoint": "v/D", "path_group": "clk",
                "path_type": "max" if mode == "setup" else "min", "type": mode,
                "slack": slack * 1e-9}]}))

    monkeypatch.setattr(sta, "execute_sta", write_reports)
    values = {"stage": stage, "corner": "typical", "top": "demo", "pdk": "sky130",
              "clock_network": "ideal", "interconnect": "none", "endpoint_group_limit": 10}
    if expected.startswith("ADVISORY_"):
        values["input_delay_exempt_ports"] = ["rst_ni"]
    result = sta.run_timing(tmp_path / "typical", values)
    if expected.startswith("ADVISORY_"):
        assert result["constraint_review_ok"] == 0
        assert result["constraint_review_status"] == "ADVISORY"
        assert result["exempt_input_delay_ports"] == ["rst_ni"]
    expected = expected.removeprefix("ADVISORY_")
    assert result["status"] == expected
    summary = sta.summarize_timing(tmp_path, {"typical": result})
    assert summary["status"] == expected
    if stage == "post_syn" and hold < 0:
        row = summary["modes"]["hold"]
        assert row["status"] == "ADVISORY" and row["role"] == "advisory"
        assert row["worst_slack_ns"] == hold and row["violating_endpoints"] == 12


def test_advisory_missing_paths_remain_review():
    """Do not confuse missing analysis evidence with measured advisory violations."""
    row = timing_metrics("worst slack min INF\nwns min 0\ntns min 0\nviolating_endpoints=0\n",
                         "post_syn", "hold", {"constraint_ok": 1}, [])
    assert row["status"] == "REVIEW" and row["worst_slack_ns"] is None
    assert timing_metrics(metrics_text("hold"), "post_syn", "hold", {"constraint_ok": 0},
                          paths("hold"))["status"] == "FAIL"


@pytest.mark.parametrize("report,ports,status", (
    ("Warning: There is 1 input port missing set_input_delay.\n  rst_ni", ["rst_ni"], "ADVISORY"),
    (" time 1ns\n capacitance 1pF\nWarning: There are 2 input ports missing set_input_delay.\n  rst_ni\n  rst2_ni", ["rst_ni", "rst2_ni"], "ADVISORY"),
    ("Warning: There is 1 input port missing set_input_delay.\n  rst_ni", [], "REVIEW"),
    ("Warning: There are 2 input ports missing set_input_delay.\n  rst_ni\n  data_i", ["rst_ni"], "REVIEW"),
    ("Warning: There is 1 input port missing set_input_delay.\n  rst_ni\nWarning: There is 1 output port missing set_output_delay.\n  out_o", ["rst_ni"], "REVIEW"),
    ("Warning: There are 2 input ports missing set_input_delay.\n  rst_ni", ["rst_ni"], "REVIEW"),
    ("Warning: There are 2 input ports missing set_input_delay.\n  rst_ni\n  rst_ni", ["rst_ni"], "REVIEW"),
    ("Warning: There is 1 unconstrained endpoint.\n  rst_ni", ["rst_ni"], "REVIEW"),
    ("", ["rst_ni"], "REVIEW"),
))
def test_reset_input_delay_exemptions_are_exact(report, ports, status):
    """Only a complete missing-input-delay report for accepted resets is advisory."""
    result = constraint_review(report, 0, ports)
    assert result["constraint_review_status"] == status
    assert bool(result["exempt_input_delay_ports"]) == (status == "ADVISORY")
    assert constraint_review("", 1, ports)["constraint_review_status"] == "PASS"


def test_reset_intent_uses_existing_config_and_accepted_sdc_note():
    from flexsoc.tasks.signoff.sta.sta import reset_delay_exemptions
    config = {"clock_domains": [{"name": "main", "clock": "clk_i", "reset": "rst_ni",
                                 "reset_polarity": "active_low"}]}
    note = "# Reset: rst_ni: active_low, domain main; EXEMPT from data I/O delay"
    assert reset_delay_exemptions(config, note) == ["rst_ni"]
    assert reset_delay_exemptions({}, note) == []
    assert reset_delay_exemptions(config, note.replace("rst_ni", "data_i")) == []
    assert reset_delay_exemptions(config, note.replace("active_low", "active_high")) == []
    assert reset_delay_exemptions(config, note.replace("main", "other")) == []
    assert reset_delay_exemptions(config, "# Reset: rst_ni") == []
    assert reset_delay_exemptions(config, "") == []
