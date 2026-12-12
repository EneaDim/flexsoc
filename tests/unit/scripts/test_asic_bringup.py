"""Exercise the runner's selected-stage contract without claiming native tool results."""
import json
from types import SimpleNamespace
import time

import pytest

from scripts import run_ip_flow as runner
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.pdk import views
from flexsoc.tasks.dv.rtl.functional import scenario


@pytest.mark.parametrize("stop_after", ("post_syn", "post_impl"))
@pytest.mark.parametrize("skip_eqy", (False, True))
@pytest.mark.parametrize("fail_sta", (False, True))
def test_asic_selection_and_summary(tmp_path, monkeypatch, skip_eqy, fail_sta, stop_after):
    """Record requested commands only, defer EQY explicitly, and preserve failures."""
    run = tmp_path / "run"
    for key, data in ((".fx/settings.json", {}), ("pdk/settings.json", {"pdk": "sky130"}),
                      ("syn/tlul/settings.json", {"parameters": {}})):
        path = run / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
    monkeypatch.setattr(EvidenceStore, "inspect_one", lambda *args: SimpleNamespace(
        state="ACCEPTED", freshness="CLEAN", integrity="VERIFIED"))
    monkeypatch.setattr(views, "accepted_technology", lambda *args: None)
    monkeypatch.setattr(scenario, "load_scenario", lambda *args, **kwargs: SimpleNamespace(rtl_parameters={}))
    flow = runner.IPFlowRunner()
    monkeypatch.setattr(flow, "require_identity", lambda *args: None)
    calls = []

    def record(workspace, *args, **kwargs):
        """Capture orchestration requests without launching native executables."""
        calls.append(args)
        return SimpleNamespace(returncode=int(fail_sta and args[:2] == ("sta", "--run")))

    monkeypatch.setattr(flow, "execute", record)
    monkeypatch.setattr(flow, "run_cli", record)
    if fail_sta:
        with pytest.raises(ValueError, match="unsuccessful analyses"):
            flow.run_asic(run, "single", "tlul", "smoke", pdk="sky130", skip_eqy=skip_eqy, stop_after=stop_after)
    else:
        flow.run_asic(run, "single", "tlul", "smoke", pdk="sky130", skip_eqy=skip_eqy, stop_after=stop_after)
    analyses = ["sta", "power_estimate", "gls", "power_analysis", "fusion"]
    if not skip_eqy:
        analyses.append("eqy")
    expected = ["syn", *analyses]
    if stop_after == "post_impl":
        expected += ["impl", *analyses]
    assert [args[0] for args in calls if args[1] == "--run"] == expected
    eqy_calls = [args for args in calls if args[0] == "eqy"]
    assert len(eqy_calls) == (0 if skip_eqy else 6 if stop_after == "post_impl" else 3)
    if stop_after == "post_syn":
        assert not any(args[0] == "impl" or "post_impl" in args for args in calls)
    assert not any(args[1] == "--summary" for args in calls if args[0] in {"syn", "impl", *analyses})
    assert not (run / ".fx/evidence").exists()
    flow.workflow_summary(run, "single", "asic", time.monotonic(), not fail_sta)
    summary = json.loads((run / ".fx/workflow_summary.json").read_text())
    assert summary["status"] == ("FAILED" if fail_sta else "PARTIAL" if skip_eqy or stop_after == "post_syn" else "COMPLETED")
    deferred = ["signoff/post_syn/tlul/eqy"] if skip_eqy else []
    if stop_after == "post_syn":
        deferred += ["impl/tlul", *[f"signoff/post_impl/tlul/{name}" for name in
                                  ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy")]]
    elif skip_eqy:
        deferred.append("signoff/post_impl/tlul/eqy")
    assert summary["deferred_analyses"] == deferred


def test_skip_eqy_is_explicit_and_asic_only(tmp_path):
    """The standard flow still includes both formal equivalence analyses."""
    args = ["--flow", "asic", "--itf", "tlul", "--run", str(tmp_path / "new")]
    assert not runner.parse_args(args).skip_eqy
    assert runner.parse_args([*args, "--skip-eqy"]).skip_eqy
    with pytest.raises(SystemExit) as exc:
        runner.parse_args(["--flow", "rtl", "--skip-eqy"])
    assert exc.value.code == 2


def test_asic_clock_target(tmp_path):
    """Use a 50 MHz single-clock fixture and a 20 ns ASIC fallback, not an override."""
    args = runner.parse_args(["--flow", "asic", "--itf", "tlul", "--run", str(tmp_path / "run")])
    assert args.period_ns == 20.0
    assert runner.fixture_settings("single")["clock_domains"][0]["period_ns"] == 20
    assert [domain["period_ns"] for domain in runner.fixture_settings("multi")["clock_domains"]] == [7, 10, 4]


def test_post_syn_stop_is_explicit_and_asic_only(tmp_path):
    """Reject physical-only settings when implementation is not selected."""
    args = ["--flow", "asic", "--itf", "tlul", "--run", str(tmp_path / "new")]
    assert runner.parse_args(args).stop_after is None
    assert runner.parse_args([*args, "--stop-after", "post_syn"]).stop_after == "post_syn"
    for options in (["--flow", "rtl", "--stop-after", "post_syn"],
                    [*args, "--stop-after", "post_syn", "--core-utilization", "40"]):
        with pytest.raises(SystemExit) as exc:
            runner.parse_args(options)
        assert exc.value.code == 2
