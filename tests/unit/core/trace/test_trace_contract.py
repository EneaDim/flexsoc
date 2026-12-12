"""Verify actual recorded L1 trace and read-only views through the public CLI."""
from tests.support.cli import CLIClient


def test_trace_recorded_result(common):
    """The actual executed test is covered and inspecting the report does not modify it."""
    cli = CLIClient()
    args = ("--ws", common, "--level", "L1", "--isolated", "--json")
    report = common / ".fx/trace/summary.json"
    before = (report.read_bytes(), report.stat().st_mtime_ns)
    for action in ("--summary", "--show"):
        result = cli.execute("trace", action, *args).require().json()
        assert result["model_covered"] == 1
        assert result["freshness"] == "CLEAN"
    assert before == (report.read_bytes(), report.stat().st_mtime_ns)


def test_trace_views_scope_and_keep_the_audit_inventory(common):
    """L1 hides RTL and later allocations; L2 includes only applicable rows."""
    import json

    cli = CLIClient()
    args = ("--ws", common, "--isolated")
    plan = common / "spec/testplan.yaml"
    plan.write_text(plan.read_text().replace("    model_cases: [test_tiny]",
                                             "    model_cases: [test_tiny]\n    tests: [smoke]")
                    + "  - id: TP5\n    requirements: [REQ-001]\n"
                    "    qualification_level: L5\n    tests: [future_scenario]\n")
    cli.execute("spec", "--validate", *args).require()
    cli.execute("trace", "--run", "--level", "L1", *args).require()
    for action in ("--summary", "--show"):
        result = cli.execute("trace", action, "--level", "L1", "--json", *args).require().json()
        assert (result["testplan_items"], result["model_required"], result["model_covered"]) == (1, 1, 1)
        assert not result["issues"] and not result["unmapped"]
        if action == "--show":
            assert [row["testplan"] for row in result["rows"]] == ["TP1"]
            assert "rtl_tests" not in result["rows"][0]
            assert "rtl_results" not in result["rows"][0]
    for mode in ("--plain", "--rich"):
        text = cli.execute("trace", "--show", "--level", "L1", mode, *args).require().stdout
        assert "1 / 1" in text and "RTL tests" not in text
        assert "TP1" in text and "TP2" not in text and "TP5" not in text
    saved = json.loads((common / ".fx/trace/summary.json").read_text())
    assert {row["testplan"] for row in saved["rows"]} == {"TP1", "TP2", "TP5"}
    cli.execute("trace", "--run", "--level", "L2", "--itf", "tlul", *args).require()
    l2 = cli.execute("trace", "--show", "--level", "L2", "--itf", "tlul", "--json", *args).require().json()
    assert [row["testplan"] for row in l2["rows"]] == ["TP1", "TP2"]
    assert l2["rtl_required"] == 2 and l2["rtl_covered"] == 0
    assert l2["model_required"] == 1 and l2["model_covered"] == 1


def test_l1_qualification_with_model_only_testplan(common):
    """A purely functional authored plan qualifies without any RTL prerequisites."""
    cli = CLIClient()
    args = ("--ws", common, "--isolated")
    plan = common / "spec/testplan.yaml"
    plan.write_text(plan.read_text().split("  - id: TP2", 1)[0])
    assert "tests:" not in plan.read_text()
    cli.execute("spec", "--validate", *args).require()
    cli.execute("mtest", "--run", *args).require()
    cli.execute("trace", "--run", "--level", "L1", *args).require()
    report = cli.execute("trace", "--show", "--level", "L1", "--json", *args).require().json()
    assert report["testplan_items"] == report["model_required"] == report["model_covered"] == 1
    assert not report["issues"] and not report["unmapped"]
    result = cli.execute("qualify", "--run", "--level", "L1", "--itf", "tlul", "--json", *args).require().json()
    assert result["status"] == "QUALIFIED"
    assert not (common / "design/rtl").exists()
    assert not (common / "dv/rtl").exists()
    assert not (common / ".fx/trace/L2").exists()


def test_l2_trace_records_partial_observations_without_model_or_l1(tmp_path):
    """An independent Trace L2 records missing prerequisites without running them."""
    cli = CLIClient()
    run = tmp_path / "run"
    args = ("--ws", run, "--isolated")
    cli.execute("config", "--init", "--name", "tiny", *args).require()
    result = cli.execute("trace", "--run", "--level", "L2", "--itf", "tlul", "--json", *args).require().json()
    assert result["status"] == "RECORDED" and result["evidence_state"] == "CLEAN"
    assert result["rtl_covered"] == 0 and result["issues"]
    assert not (run / ".fx/trace/summary.json").exists()
    assert not (run / "design/model").exists()
    assert not (run / "dv/model").exists()
    assert not (run / "dv/rtl").exists()
