"""Exercise native fx report actions with real readers and controlled browser boundaries."""
import json
from pathlib import Path

import pytest

from flexsoc.interfaces.cli import review
from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.config.context import RuntimeSettings
from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """Create a real empty configured workspace for independent report readers."""
    run = tmp_path / "ws"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert FlexSoCCLI()(["config", "--init", "--name", "probe", "--isolated"]) == 0
    return run


def snapshot(workspace):
    """Capture source workspace bytes to detect unintended mutations."""
    return {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}


@pytest.mark.parametrize("stage", sorted(review.REVIEW_STAGES))
def test_stage_report_actions(workspace, tmp_path, monkeypatch, stage):
    """Generate and view each real stage snapshot without rerunning its tools."""
    cli = FlexSoCCLI()
    launched = []
    monkeypatch.setattr(review, "open_report", launched.append)
    before = snapshot(workspace)
    scope = ["--itf", "tlul", "--isolated"]
    if stage in {"sta", "power_estimate", "power_analysis", "fusion"}:
        scope += ["--stage", "post_syn"]
    if stage in {"power_analysis", "fusion"}:
        scope += ["--test", "smoke"]
    output = tmp_path / "view"
    assert cli([stage, "--view", "--report-output", str(output), *scope]) == 0
    assert launched == [output / "index.html"]
    assert (output / "report.json").is_file()
    assert json.loads((output / "report.json").read_text())["stage"] == stage
    # Report-only does not invoke the browser and cannot overwrite a snapshot.
    output2 = tmp_path / "report"
    assert cli([stage, "--report", "--report-output", str(output2), *scope]) == 0
    assert launched == [output / "index.html"]
    assert cli([stage, "--report", "--report-output", str(output2), *scope]) == 1
    assert cli([stage, "--report", "--run", *scope]) == 2
    assert cli([stage, "--report", "--json", *scope]) == 2
    assert snapshot(workspace) == before


def test_scope_and_default_destination(workspace, monkeypatch):
    """Use remembered interface only when allowed, without persisting report preferences."""
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    RuntimeSettings(workspace).update(lambda settings: settings.update(shared={"itf": "tlul"}))
    before = snapshot(workspace)
    paths = []
    monkeypatch.setattr(review, "open_report", paths.append)
    assert FlexSoCCLI()(["graph", "--view"]) == 0
    assert paths[0].is_relative_to(workspace.with_name("ws-reports"))
    data = json.loads(paths[0].with_name("report.json").read_text())
    assert data["context"]["interface"] == "tlul"
    assert snapshot(workspace) == before
    assert FlexSoCCLI()(["syn", "--report", "--report-output", str(workspace / "bad"), "--itf", "tlul"]) == 1
    assert not (workspace / "bad").exists()


def test_detailed_native_model_view(workspace, monkeypatch):
    """Keep the preexisting specialized Model HTML rather than replacing it with a summary."""
    cli = FlexSoCCLI()
    for cmd in (["model", "--setup"], ["mtest", "--setup"]):
        assert cli([*cmd, "--isolated"]) == 0
    opened = []
    monkeypatch.setattr(review, "open_report", opened.append)
    assert cli(["mtest", "--view", "--isolated"]) == 0
    assert opened == [workspace / "dv/model/reports/index.html"]
    assert "Model Verification Explorer" in opened[0].read_text()
    assert not (workspace / "dv/model/results").exists()
    assert cli(["mtest", "--view", "--run", "--isolated"]) == 2


def test_dashboard_view(workspace, tmp_path, monkeypatch):
    """Generate the full multi-workload linked dashboard without touching workspace bytes."""
    out = tmp_path / "dashboard"
    opened = []
    monkeypatch.setattr(review, "open_report", opened.append)
    before = snapshot(workspace)
    assert FlexSoCCLI()(["report", "--view", "--itf", "tlul", "--test", "smoke", "--test", "tracking",
                         "--output", str(out)]) == 0
    assert opened == [out / "index.html"]
    assert (out / "power_analysis/tracking/index.html").is_file()
    assert snapshot(workspace) == before


def test_ppa_cli_delegation_and_exit_status(workspace, tmp_path, monkeypatch):
    """Check explicit profile selection, view-only mode and feasible-candidate exit semantics."""
    from flexsoc.exploration import synthesis

    calls, opened = [], []
    monkeypatch.setattr(review, "open_report", opened.append)

    def explore(source, output, project, interface, profiles, activity, duty, path_limit, *, stage_progress):
        """Observe the CLI boundary without claiming a native tool result."""
        assert callable(stage_progress)
        calls.append((source, project, interface, profiles, activity, duty, path_limit))
        output.mkdir()
        (output / "index.html").write_text("controlled test")
        return {"profiles": list(profiles), "trials": [{"profile": profile, "valid": True,
                    "feasible": profile == "area3", "power_scenarios": {"vectorless": {"valid": profile == "area3"}}}
                    for profile in profiles]}

    monkeypatch.setattr(synthesis, "explore", explore)
    cli = FlexSoCCLI()
    out = tmp_path / "ppa"
    assert cli(["ppa", "--run", "--view", "--itf", "tlul", "--output", str(out), "--isolated", "--require-complete"]) == 1
    assert calls == [(workspace, Path.cwd(), "tlul", SYNTHESIS_PROFILES, .1, .5, 10)]
    assert opened == [out / "index.html"]
    assert cli(["ppa", "--view", "--output", str(out)]) == 0
    assert len(calls) == 1 and len(opened) == 2
    assert cli(["ppa", "--view", "--output", str(out), "--profile", "area3"]) == 2
    other = tmp_path / "selected"
    assert cli(["ppa", "--run", "--itf", "tlul", "--profile", "area3", "--activity", ".2",
                "--output", str(other)]) == 0
    assert calls[-1][3:] == (("area3",), .2, .5, 10)
    assert len(opened) == 2


def test_detailed_native_rtl_view(tmp_path, monkeypatch):
    """Keep the native RTL scenario explorer and do not execute simulation."""
    from scripts.run_ip_flow import seed_fixture

    workspace = tmp_path / "rtl"
    cli = FlexSoCCLI()
    monkeypatch.setenv("FLEXSOC_WS", str(workspace))
    assert cli(["config", "--init", "--name", "demo", "--isolated"]) == 0
    seed_fixture(workspace, "single", "dv/rtl/functional")
    opened = []
    monkeypatch.setattr(review, "open_report", opened.append)
    assert cli(["rtest", "--view", "--itf", "tlul", "--test", "smoke", "--isolated"]) == 0
    assert opened == [workspace / "dv/rtl/functional/reports/tlul/scenario-smoke.html"]
    assert "No recorded execution" in opened[0].read_text()
    assert not (workspace / "dv/rtl/functional/interfaces/tlul/results").exists()


def test_strict_exploration_status():
    """Accept measured timing failures but reject missing trials or invalid power."""
    from flexsoc.exploration.synthesis import exploration_status

    data = {"profiles": ["area3", "delay0"], "trials": [
        {"profile": "area3", "valid": True, "feasible": True, "power_scenarios": {"vectorless": {"valid": True}}},
        {"profile": "delay0", "valid": True, "feasible": False, "power_scenarios": {"vectorless": {"valid": True}}}]}
    assert exploration_status(data, True) == 0
    data["trials"][1]["valid"] = False
    assert exploration_status(data) == 0 and exploration_status(data, True) == 1
    data["trials"].pop()
    assert exploration_status(data, True) == 1


def test_ppa_missing_config_is_actionable(tmp_path, monkeypatch, capsys):
    """Reject an uninitialized source without generating output or accepting inputs."""
    source = tmp_path / "missing"
    monkeypatch.setenv("FLEXSOC_WS", str(source))
    cli = FlexSoCCLI()
    assert cli(["ppa", "--run"]) == 1
    error = capsys.readouterr().err
    assert "not initialized" in error and str(source / ".fx/settings.json") in error
    assert "--flow rtl" in error and "--ws" in error
    assert not list(tmp_path.iterdir())
    assert cli(["ppa", "--run", "--itf", "tlul"]) == 1
    assert not list(tmp_path.iterdir())


def test_ppa_defaults_and_latest_snapshot(workspace, monkeypatch, capsys):
    """Infer a unique SYN scope; allocate new outputs and reopen only an existing snapshot."""
    from flexsoc.exploration import synthesis

    settings = workspace / "syn/tlul/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{}')
    calls, opened = [], []

    def explore(source, output, project, interface, profiles, activity, duty, path_limit, *, stage_progress):
        """Record the CLI boundary without running or simulating native tools."""
        assert callable(stage_progress)
        calls.append((source, output, interface, profiles, activity, duty, path_limit))
        output.mkdir(parents=True)
        (output / "index.html").write_text("controlled test")
        (output / "report.json").write_text(json.dumps({"schema": 1, "source": str(source)}))
        return {"profiles": list(profiles), "trials": [{"profile": "area3", "valid": True,
                    "feasible": True, "power_scenarios": {"vectorless": {"valid": True}}}]}

    monkeypatch.setattr(synthesis, "explore", explore)
    monkeypatch.setattr(review, "open_report", opened.append)
    cli = FlexSoCCLI()
    before = snapshot(workspace)
    assert cli(["ppa", "--view"]) == 1
    assert "No automatic PPA snapshot" in capsys.readouterr().err
    assert cli(["ppa", "--run", "--view"]) == 0
    assert calls[0][0] == workspace
    assert calls[0][2:] == ("tlul", SYNTHESIS_PROFILES, .1, .5, 10)
    first = calls[0][1]
    assert first.parent == workspace.with_name("ws-reports") / "ppa"
    assert opened == [first / "index.html"]
    assert cli(["ppa", "--run", "--profile", "area3"]) == 0
    second = calls[1][1]
    assert second != first and first.is_dir()
    assert cli(["ppa", "--view"]) == 0
    assert opened[-1] == second / "index.html" and len(calls) == 2
    assert cli(["ppa", "--view", "--ws", str(workspace)]) == 0
    assert snapshot(workspace) == before
    another = workspace / "syn/axi_lite/settings.json"
    another.parent.mkdir(parents=True)
    another.write_text('{}')
    assert cli(["ppa", "--run"]) == 2
    assert "Cannot infer --itf" in capsys.readouterr().err
    assert len(calls) == 2
    assert cli(["ppa", "--run", "--itf", "tlul", "--profile", "area3"]) == 0
    assert len(calls) == 3


def test_ppa_observes_real_processes_for_each_executed_stage(workspace, tmp_path, monkeypatch, capsys):
    """Exercise the shared CLI observer with real Python children at a controlled stage boundary."""
    import sys

    from flexsoc.executors.process import ExecutionContext
    from flexsoc.exploration import synthesis

    runners = []
    opened = []
    monkeypatch.setattr(review, "open_report", opened.append)

    def stage(api, request, common, settings, values):
        """Run a real child for presentation testing, without pretending to execute EDA."""
        profile = common["run_dir"].name
        name = request.__name__
        runner = ExecutionContext.current().processes
        runners.append((profile, name, runner))
        code = 7 if profile == "delay0" and name == "SynRequest" else 0
        runner.run([sys.executable, "-c", f"raise SystemExit({code})"],
                   capture_output=True, phase=name)
        if code:
            raise RuntimeError("controlled process failure")
        return {"status": "GENERATED", "authored": "CLEAN", "freshness": "CLEAN", "integrity": "VERIFIED"}

    def explore(source, output, project, interface, profiles, activity, duty, path_limit, *, stage_progress):
        """Exercise real trial sequencing without requiring the external toolchain."""
        output.mkdir()
        (output / "index.html").write_text("controlled test")
        for profile in profiles:
            synthesis.run_trial(output / profile, project, interface, profile, {},
                                activity, duty, path_limit, stage_progress=stage_progress)
        return {"profiles": list(profiles), "trials": [{"profile": "area3", "valid": True,
                    "feasible": True, "power_scenarios": {"vectorless": {"valid": True}}}]}

    monkeypatch.setattr(synthesis, "stage", stage)
    monkeypatch.setattr(synthesis, "explore", explore)
    cli = FlexSoCCLI()
    capsys.readouterr()
    before = snapshot(workspace)
    output = tmp_path / "progress"
    assert cli(["ppa", "--run", "--view", "--itf", "tlul", "--output", str(output),
                "--profile", "delay0", "--profile", "area3"]) == 0
    captured = capsys.readouterr()
    assert "PPA / delay0 / syn: running" in captured.err
    assert "PPA / delay0 / sta: running" not in captured.err
    assert "PPA / area3 / syn: running" in captured.err
    assert "PPA / area3 / sta: running" in captured.err
    assert "PPA / area3 / power_estimate: running" in captured.err
    assert "[EDA] SynRequest / Python running..." in captured.err
    assert "exit=7" in captured.err and "elapsed=" in captured.err
    assert "delay0 / sta: NOT_RUN" in captured.out
    assert [(p, n) for p, n, _ in runners] == [("delay0", "SynRequest"),
        ("area3", "SynRequest"), ("area3", "StaRequest"), ("area3", "PowerEstimateRequest")]
    assert len({id(runner) for _, _, runner in runners}) == 4
    assert [runner.observed[0]["returncode"] for _, _, runner in runners] == [7, 0, 0, 0]
    assert all(ExecutionContext.current().processes is not runner for _, _, runner in runners)
    assert snapshot(workspace) == before
    assert cli(["ppa", "--view", "--output", str(output)]) == 0
    assert len(runners) == 4 and opened == [output / "index.html"] * 2
    assert "[EDA]" not in capsys.readouterr().err


def test_ppa_select_and_refresh_actions(tmp_path, monkeypatch, capsys):
    """Exercise CLI selection and HTML refresh without invoking the explorer."""
    from flexsoc.exploration import handoff, synthesis
    from flexsoc.exploration.report import write_report

    cli = FlexSoCCLI()
    output = tmp_path / "ppa"
    output.mkdir()
    write_report(output, {"schema": 1, "trials": [], "power_scenarios": []})
    calls, opened = [], []

    def select(path, profile, project):
        """Capture the selection boundary, returning the original trial path."""
        calls.append((path, profile, project))
        return path / "trials" / profile

    def forbidden(*args, **kwargs):
        """Fail if either inspection action starts a new trial."""
        pytest.fail("unexpected exploration")

    monkeypatch.setattr(handoff, "select_candidate", select)
    monkeypatch.setattr(synthesis, "explore", forbidden)
    monkeypatch.setattr(review, "open_report", opened.append)
    scope = ["--output", str(output)]
    assert cli(["ppa", "--select", "area8", *scope]) == 0
    assert capsys.readouterr().out.strip() == str(output / "trials/area8")
    assert calls == [(output, "area8", Path.cwd())] and not opened
    original = (output / "report.json").read_bytes()
    assert cli(["ppa", "--refresh", "--view", *scope]) == 0
    assert opened == [output / "index.html"]
    assert (output / "report.json").read_bytes() == original
    assert cli(["ppa", "--select", "area8", "--run", *scope]) == 2
    assert cli(["ppa", "--select", "area8", "--view", *scope]) == 2
    assert cli(["ppa", "--refresh", "--run", *scope]) == 2
    assert cli(["ppa", "--select", "area8", "--activity", ".2", *scope]) == 2


def test_ppa_persistent_preferences(workspace, tmp_path, monkeypatch):
    """Reuse valid trial settings but never reuse a production destination."""
    from flexsoc.exploration import synthesis

    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    calls = []
    opened = []
    monkeypatch.setattr(review, "open_report", opened.append)

    def explore(source, output, project, interface, profiles, activity, duty, path_limit, *, stage_progress):
        calls.append((output, interface, profiles, activity, duty, path_limit))
        output.mkdir(parents=True)
        (output / "index.html").write_text("controlled test")
        (output / "report.json").write_text(json.dumps({"schema": 1, "source": str(source)}))
        return {"profiles": list(profiles), "trials": [{"profile": profile, "valid": True,
                    "feasible": True, "power_scenarios": {"vectorless": {"valid": True}}} for profile in profiles]}

    monkeypatch.setattr(synthesis, "explore", explore)
    cli = FlexSoCCLI()
    first = tmp_path / "explicit"
    assert cli(["ppa", "--run", "--itf", "tlul", "--profile", "area8", "--activity", ".2",
                "--require-complete", "--output", str(first)]) == 0
    assert cli(["ppa", "--view"]) == 0
    assert opened == [first / "index.html"]
    assert cli(["ppa", "--run"]) == 0
    assert calls[0][1:] == calls[1][1:] == ("tlul", ("area8",), .2, .5, 10)
    assert calls[1][0] != first
    assert cli(["ppa", "--view"]) == 0
    assert opened[-1] == calls[1][0] / "index.html"
    prefs = RuntimeSettings(workspace).read()
    assert prefs["ppa"]["require_complete"] is True
    assert cli(["ppa", "--run", "--no-require-complete"]) == 0
    assert RuntimeSettings(workspace).read()["ppa"]["require_complete"] is False
    assert cli(["config", "--unset-option", "ppa.profiles"]) == 0
    assert cli(["ppa", "--run"]) == 0
    assert calls[-1][2] == SYNTHESIS_PROFILES
