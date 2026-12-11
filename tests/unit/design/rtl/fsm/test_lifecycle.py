"""Verify independent input and generation Evidence and safe publication."""
from pathlib import Path

import pytest

from flexsoc.api.design.rtl.fsm.api import FSMAPI
from flexsoc.tasks.design.rtl.fsm import FSMRequest


def execute(workspace, action, *, publish=False, name="controller"):
    """Invoke the real public API and default LocalExecutor."""
    return FSMAPI().execute(FSMRequest(action, name, workspace, publish))


def snapshot(workspace):
    """Capture all file bytes and modification times for read-only assertions."""
    return {p.relative_to(workspace): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in workspace.rglob("*") if p.is_file()}


def test_explicit_lifecycle(tmp_path):
    """Keep authored acceptance, generation and reads separate."""
    run = tmp_path / "run"
    assert execute(run, "summary").status == "NOT_RUN"
    assert not run.exists()
    created = execute(run, "setup")
    assert created.status == "CREATED"
    assert created.authored.state == "MISSING"
    assert created.generation.state == "MISSING"
    assert not created.outputs
    before = snapshot(run)
    assert execute(run, "setup").status == "PRESERVED"
    assert snapshot(run) == before
    with pytest.raises(ValueError, match="not accepted"):
        execute(run, "run")
    assert snapshot(run) == before
    accepted = execute(run, "validate")
    assert accepted.authored.state == "ACCEPTED"
    assert accepted.generation.state == "MISSING"
    generated = execute(run, "run")
    assert generated.status == "GENERATED"
    assert generated.generation.freshness == "CLEAN"
    assert generated.generation.integrity == "VERIFIED"
    assert set(Path(p).suffix for p in generated.outputs) == {".sv", ".gv", ".json"}
    assert len(generated.outputs) == 4
    assert set(generated.generation.inputs) == set(accepted.authored.inputs)
    assert not (run / "design/rtl/core").exists()
    before = snapshot(run)
    for action in ("show", "summary"):
        result = execute(run, action)
        assert result.details["steps"] == 2
        assert ("patterns" in result.details) == (action == "show")
    assert snapshot(run) == before
    source = run / "design/rtl/fsm/controller/controller.txt"
    source.write_text(source.read_text() + "# author edit\n")
    stale = execute(run, "summary")
    assert stale.authored.freshness == stale.generation.freshness == "STALE"
    with pytest.raises(ValueError, match="not accepted"):
        execute(run, "run")
    assert execute(run, "validate").generation.freshness == "STALE"
    assert execute(run, "run").generation.freshness == "CLEAN"


def test_invalid_edit_keeps_acceptance(tmp_path):
    """Reject invalid edits without replacing the prior accepted record."""
    execute(tmp_path, "setup")
    accepted = execute(tmp_path, "validate")
    source = Path(accepted.inputs[0])
    source.write_text('IDLE -> BUSY : "a & ~a";\nBUSY -> IDLE : "1";\n')
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match="No truth-table solution"):
        execute(tmp_path, "validate")
    assert snapshot(tmp_path) == before
    assert execute(tmp_path, "summary").authored.freshness == "STALE"


def test_publish_rtl_preserves_authored_files(tmp_path):
    """Publish explicitly and never replace unowned or edited RTL."""
    execute(tmp_path, "setup")
    execute(tmp_path, "validate")
    generated = execute(tmp_path, "run")
    core = tmp_path / "design/rtl/core"
    core.mkdir()
    target = core / "controller.sv"
    target.write_text("// authored core\n")
    before = snapshot(tmp_path)
    with pytest.raises(FileExistsError, match="unowned or edited"):
        execute(tmp_path, "run", publish=True)
    assert snapshot(tmp_path) == before
    target.unlink()
    published = execute(tmp_path, "run", publish=True)
    assert len(published.outputs) == 6
    assert (core / "controller_pkg.sv").is_file()
    assert target.read_bytes() == Path(next(p for p in generated.outputs if p.endswith("controller.sv"))).read_bytes()
    with pytest.raises(ValueError, match="repeat --publish-rtl"):
        execute(tmp_path, "run")
    target.write_text("// manually edited\n")
    before = snapshot(tmp_path)
    with pytest.raises(FileExistsError, match="unowned or edited"):
        execute(tmp_path, "run", publish=True)
    assert snapshot(tmp_path) == before
    assert execute(tmp_path, "summary").generation.freshness == "STALE"


def test_corrupt_evidence_and_symlink(tmp_path):
    """Reject corrupted records and unsafe output paths without writing files."""
    execute(tmp_path, "setup")
    execute(tmp_path, "validate")
    generated = execute(tmp_path, "run")
    generated.generation.record.with_suffix(".sha256").write_text("invalid\n")
    assert execute(tmp_path, "show").generation.integrity == "CORRUPT"
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match="corrupt"):
        execute(tmp_path, "run")
    assert snapshot(tmp_path) == before
    other = tmp_path / "outside"
    other.mkdir()
    (tmp_path / "design/rtl/fsm/unsafe").symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe"):
        execute(tmp_path, "setup", name="unsafe")
    assert not list(other.iterdir())


def test_multiple_fsms_and_invalid_requests(tmp_path):
    """Keep selected names independent and reject invalid operation selectors."""
    execute(tmp_path, "setup", name="first")
    execute(tmp_path, "validate", name="first")
    execute(tmp_path, "setup", name="second")
    assert execute(tmp_path, "summary", name="second").authored.state == "MISSING"
    assert execute(tmp_path, "summary", name="first").authored.state == "ACCEPTED"
    for action, name, publish in (("unknown", "first", False), ("setup", "../bad", False),
                                  ("setup", "first", True)):
        before = snapshot(tmp_path)
        with pytest.raises(ValueError):
            execute(tmp_path, action, name=name, publish=publish)
        assert snapshot(tmp_path) == before


def test_api_executes_one_task(tmp_path):
    """Observe a real Executor submission without replacing the technical producer."""
    from flexsoc.executors.local import LocalExecutor

    class CountingExecutor(LocalExecutor):
        """Count actual calls while preserving the LocalExecutor implementation."""

        def __init__(self):
            """Initialize an invocation-local count."""
            self.calls = 0

        def execute(self, task):
            """Count one task and execute it through the real Executor."""
            self.calls += 1
            return super().execute(task)

    executor = CountingExecutor()
    result = FSMAPI(executor).execute(FSMRequest("setup", "controller", tmp_path))
    assert result.status == "CREATED" and executor.calls == 1
