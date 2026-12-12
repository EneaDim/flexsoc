"""Verify distinct ASIC API contracts and exact single-Task execution."""
from pathlib import Path

import pytest

from flexsoc.api.syn import SynAPI, SynRequest, SynResult
from flexsoc.api.impl import ImplAPI, ImplRequest, ImplResult
from flexsoc.api.signoff import SignoffAPI, SignoffRequest, SignoffResult
from flexsoc.api.signoff.sta import StaAPI, StaRequest, StaResult
from flexsoc.api.signoff.power_estimate import PowerEstimateAPI, PowerEstimateRequest, PowerEstimateResult
from flexsoc.api.signoff.gls import GlsAPI, GlsRequest, GlsResult
from flexsoc.api.signoff.power_analysis import PowerAnalysisAPI, PowerAnalysisRequest, PowerAnalysisResult
from flexsoc.api.signoff.fusion import FusionAPI, FusionRequest, FusionResult
from flexsoc.api.signoff.eqy import EqyAPI, EqyRequest, EqyResult
from flexsoc.executors.local import LocalExecutor
from tests.support.cli import CLIClient


CASES = (
    (SynAPI, SynRequest, SynResult, "SynTask", "syn/reg_iface"),
    (ImplAPI, ImplRequest, ImplResult, "ImplTask", "impl/reg_iface"),
    (StaAPI, StaRequest, StaResult, "StaTask", "signoff/post_syn/reg_iface/sta"),
    (PowerEstimateAPI, PowerEstimateRequest, PowerEstimateResult, "PowerEstimateTask", "signoff/post_syn/reg_iface/power_estimate"),
    (GlsAPI, GlsRequest, GlsResult, "GlsTask", "signoff/post_syn/reg_iface/gls/smoke"),
    (PowerAnalysisAPI, PowerAnalysisRequest, PowerAnalysisResult, "PowerAnalysisTask", "signoff/post_syn/reg_iface/power_analysis/smoke"),
    (FusionAPI, FusionRequest, FusionResult, "FusionTask", "signoff/post_syn/reg_iface/fusion/smoke"),
    (EqyAPI, EqyRequest, EqyResult, "EqyTask", "signoff/post_syn/reg_iface/eqy"),
)


class ObservedExecutor(LocalExecutor):
    """Record submitted tasks while delegating to the real executor."""

    def __init__(self):
        """Start an empty observation list."""
        self.tasks = []

    def execute(self, task):
        """Record and perform exactly the submitted task."""
        self.tasks.append(task)
        return super().execute(task)


@pytest.mark.parametrize("api,request_type,result_type,task_name,scope", CASES)
def test_concrete_api_contract(tmp_path, api, request_type, result_type, task_name, scope):
    """Create and accept owned settings, then inspect without producing artifacts."""
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    executor = ObservedExecutor()
    for action, expected in (("setup", "CREATED"), ("validate", "ACCEPTED"), ("show", "NOT_RUN")):
        result = api(executor).execute(request_type(action=action, run_dir=run))
        assert type(result) is result_type and result.status == expected
        assert result.stage == scope
        assert result.as_dict()["stage"] == scope
    assert [type(task).__name__ for task in executor.tasks] == [task_name] * 3
    assert (run / scope / "settings.json").is_file()
    assert not (run / scope / "attempts").exists()
    task = executor.tasks[-1]
    if hasattr(task, "source_names"):
        source = Path(__file__).resolve().parents[3] / "src/flexsoc/tasks/signoff"
        template_root = source.parents[1] / "templates/signoff"
        assert all((source / name).is_file() for name in task.source_names)
        assert all((template_root / name).is_file() for name in task.template_names)


def test_aggregate_is_read_only(tmp_path):
    """Use only one read-only aggregate Task with no producer dispatch."""
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    executor = ObservedExecutor()
    result = SignoffAPI(executor).execute(SignoffRequest(action="show", run_dir=run))
    assert type(result) is SignoffResult and result.status == "NOT_RUN"
    assert len(executor.tasks) == 1 and type(executor.tasks[0]).__name__ == "SignoffTask"
    with pytest.raises(ValueError, match="read-only"):
        SignoffAPI(executor).execute(SignoffRequest(action="run", run_dir=run))
    assert not (run / "signoff").exists()
