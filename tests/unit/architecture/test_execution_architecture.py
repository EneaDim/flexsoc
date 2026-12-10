"""Exercise the shared execution contract with real local processes and readers."""
import sys

import pytest

from flexsoc.executors.local import LocalExecutor
from flexsoc.executors.process import ExecutionContext, ExecutionMetrics
from flexsoc.interfaces.cli.main import COMMANDS, FlexSoCCLI
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import RuntimeSettings, Workspace


class NativeExit(InternalTask[int]):
    """Return the actual exit status of an isolated Python child."""

    def run(self) -> int:
        """Run one native command through the active invocation context."""
        return ExecutionContext.current().processes.run(
            [sys.executable, "-c", "raise SystemExit(7)"], capture_output=True).returncode


def test_context_isolation_and_restoration():
    """Bind one context for nested calls and restore it even after an error."""
    outer, inner = ExecutionContext(), ExecutionContext()
    executor = LocalExecutor()
    with outer.activate():
        assert executor.execute(NativeExit()) == 7
        with pytest.raises(RuntimeError, match="test exception"):
            with inner.activate():
                assert executor.execute(NativeExit()) == 7
                raise RuntimeError("test exception")
        assert ExecutionContext.current() is outer
    assert ExecutionContext.current() not in (outer, inner)
    assert [event["returncode"] for event in outer.processes.observed] == [7]
    assert [event["returncode"] for event in inner.processes.observed] == [7]


def test_workspace_and_metrics_are_independent(tmp_path):
    """Measure a real process without modifying authored or operational settings."""
    run = tmp_path / "run"
    assert Workspace(run).root == run
    assert not run.exists()
    assert RuntimeSettings(run).read() == {}
    (run / ".flexsoc").mkdir(parents=True)
    metrics = ExecutionMetrics(run)
    with ExecutionContext().activate() as context:
        result = context.processes.run([sys.executable, "-c", "from pathlib import Path; Path('artifact').write_text('abc')"], cwd=run)
        record, path = metrics.publish("test", result.returncode, metrics.elapsed, context.processes.observed)
    assert record["written_bytes"] == 3 and path.is_file()
    assert not (run / ".flexsoc/settings.json").exists()
    assert not (run / ".flexsoc/cli_settings.json").exists()
    alias = tmp_path / "alias"
    alias.symlink_to(run, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe run directory"):
        Workspace(alias / "child")


def test_public_help_catalogue_is_complete_and_read_only(tmp_path, monkeypatch, capsys):
    """Every advertised command has standalone help without a workspace."""
    run = tmp_path / "not-created"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["-h"]) == 0
    help_text = capsys.readouterr().out
    for command in COMMANDS:
        assert f"  {command} " in help_text
        assert cli([command, "-h"]) == 0, command
        assert capsys.readouterr().out
    assert not run.exists()


def test_api_delegates_once_to_injected_executor(tmp_path):
    """Use the real Config Task and count invocations at the public API boundary."""
    from flexsoc.api.config.api import ConfigAPI
    from flexsoc.tasks.config.config import ConfigRequest

    class CountingExecutor(LocalExecutor):
        """Observe submissions while retaining real local execution."""

        def __init__(self):
            """Start with an empty invocation-local observation list."""
            self.tasks = []

        def execute(self, task):
            """Record one submission and delegate to the production executor."""
            self.tasks.append(task)
            return super().execute(task)

    executor = CountingExecutor()
    run = tmp_path / "run"
    result = ConfigAPI(executor).execute(ConfigRequest("init", run, {"name": "probe"}))
    assert result.run_dir == run and result.saved_values["name"] == "probe"
    assert len(executor.tasks) == 1
    assert (run / ".flexsoc/settings.json").is_file()


def test_model_report_uses_shared_offline_palette(tmp_path, monkeypatch, capsys):
    """Generate a real unrun Model report without inventing testcase results."""
    cli = FlexSoCCLI()
    run = tmp_path / "model"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    for args in (["config", "--init", "--name", "probe"],
                 ["model", "--setup"], ["mtest", "--setup"], ["mtest", "--report"]):
        assert cli([*args, "--isolated"]) == 0, capsys.readouterr()
    report = (run / "dv/model/reports/index.html").read_text()
    assert "--orange:#ff9b3d" in report and "--blue:#64c9ff" in report
    assert "FlexSoC · Model Verification Explorer" in report and "NOT_RUN" in report
    assert not (run / "dv/model/results").exists()


def test_domain_tasks_do_not_construct_other_tasks():
    """Keep Task dispatch at the API boundary, not in technical domain readers."""
    import ast
    from pathlib import Path
    from flexsoc import tasks

    violations = []
    for path in Path(tasks.__file__).parent.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = (node.func.id if isinstance(node.func, ast.Name) else
                    node.func.attr if isinstance(node.func, ast.Attribute) else "")
            if name.endswith("Task") and name[:1].isupper():
                violations.append(f"{path.name}:{node.lineno}: {name}")
    assert not violations, violations
