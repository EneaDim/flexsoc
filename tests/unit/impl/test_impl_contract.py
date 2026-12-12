"""Verify physical lifecycle, native checkpoint orchestration and report projection."""
import json
from pathlib import Path
import pytest
from flexsoc.api.impl.api import ImplAPI, ImplRequest
from flexsoc.executors.local import LocalExecutor
from tests.support.cli import CLIClient


def test_impl_lifecycle(tmp_path):
    """Exercise the API/Executor on authored settings, then observe stale acceptance."""
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    api = ImplAPI(LocalExecutor())
    request = ImplRequest("setup", run)
    result = api.execute(request)
    path = Path(result.settings)
    original = path.read_bytes()
    assert result.status == "CREATED"
    assert api.execute(request).status == "PRESERVED"
    assert path.read_bytes() == original
    assert api.execute(ImplRequest("validate", run)).authored == "CLEAN"
    settings = json.loads(original)
    settings["jobs"] = 3
    path.write_text(json.dumps(settings))
    assert api.execute(ImplRequest("show", run)).authored == "STALE"
    with pytest.raises(ValueError, match="ACCEPTED/CLEAN/VERIFIED"):
        api.execute(ImplRequest("run", run))
    assert api.execute(ImplRequest("setup", run)).status == "PRESERVED"
    assert json.loads(path.read_text())["jobs"] == 3
    assert api.execute(ImplRequest("validate", run)).status == "ACCEPTED"
    with pytest.raises(ValueError, match="missing, failed or stale"):
        api.execute(ImplRequest("run", run))
    assert not (run / "impl/reg_iface/attempts").exists()



def test_physical_qor_native_checkpoint_selection(tmp_path):
    """Retain conflicting/missing metrics without accepting or fabricating values."""
    from flexsoc.tasks.impl.qor import physical_qor
    (tmp_path / "6_report.json").write_text('{"finish__design__instance__area":100,"finish__timing__setup__ws":0.25, "finish__timing__setup__ws":-0.1}')
    (tmp_path / "5_2_route.json").write_text('{"detailedroute__route__wirelength":150,"detailedroute__route__drc_errors":0}')
    result = physical_qor(tmp_path)
    assert result["metrics"]["cell_area_um2"] == 100
    assert result["metrics"]["route_drc_errors"] == 0
    assert result["metrics"]["setup_ws_ns"] is None
    assert result["coverage"] == "PARTIAL"
    assert result["checkpoints"]["6_report"]["conflicting_keys"] == ["finish__timing__setup__ws"]
    assert physical_qor(tmp_path / "missing")["coverage"] == "UNAVAILABLE"



@pytest.mark.parametrize("fail_target", (None, "3_3_place_gp"))
def test_physical_phase_targets_with_real_make(tmp_path, monkeypatch, fail_target):
    """Use a real dependency-aware Makefile fixture; this is not an EDA routing test."""
    import shutil
    from flexsoc.executors.process import ExecutionContext
    from flexsoc.tasks.impl import impl
    from flexsoc.tasks.core.asic import native

    make = shutil.which("make")
    if make is None:
        pytest.skip("GNU Make unavailable for orchestration fixture")
    phases = impl.physical_phases("test_platform", "test_top")
    assert len(phases) == 16
    assert phases[0]["target"] == "1_synth" and phases[-1]["target"] == "finish"
    assert not any(row["target"].startswith("do-") for row in phases)
    config = tmp_path / "Makefile"
    previous = []
    rules = []
    for phase in phases:
        target = phase["target"]
        files = phase["checkpoints"]
        rules.extend([f".PHONY: {target}", f"{target}: {' '.join(files)}"])
        for path in files:
            rules.append(f"{path}: {' '.join(previous)}")
            if target == fail_target:
                rules.append("\tfalse")
            else:
                rules.extend(["\t@mkdir -p $(@D)", "\t@printf 'fixture output\\n' > $@"])
        previous = files
    config.write_text("\n".join(rules) + "\n")

    def execute_fixture(tech, config, work, log, target, jobs):
        """Use GNU Make and the real native subprocess boundary for the fixture only."""
        native([make, "-f", config, target], work, log, phase="native fixture")

    monkeypatch.setattr(impl, "execute_orfs", execute_fixture)
    with ExecutionContext().activate() as ctx:
        if fail_target:
            with pytest.raises(RuntimeError, match="exited"):
                impl.run_physical(None, config, tmp_path, 1, phases)
            index = next(i for i, row in enumerate(phases) if row["target"] == fail_target)
            assert all(row["status"] == "COMPLETED" for row in phases[:index])
            assert phases[index]["status"] == "FAILED"
            assert all(row["status"] == "PENDING" for row in phases[index + 1:])
            assert len(ctx.processes.observed) == index + 1
        else:
            impl.run_physical(None, config, tmp_path, 1, phases)
            assert all(row["status"] == "COMPLETED" for row in phases)
            assert all(row["elapsed_seconds"] >= 0 for row in phases)
            assert all((tmp_path / row["driver_log"]).is_file() for row in phases)
            assert [event["argv"][-1] for event in ctx.processes.observed] == [row["target"] for row in phases]
            assert ctx.processes.observed[0]["phase"].startswith("01/16")
            resumed = impl.physical_phases("test_platform", "test_top")
            impl.run_physical(None, config, tmp_path, 1, resumed)
            assert all(row["status"] == "REUSED" for row in resumed)



def test_physical_zero_exit_missing_checkpoint(tmp_path, monkeypatch):
    """An actual zero-exit Make command cannot certify a missing checkpoint."""
    import shutil
    from flexsoc.tasks.impl import impl
    from flexsoc.tasks.core.asic import native

    make = shutil.which("make")
    if make is None:
        pytest.skip("GNU Make unavailable for orchestration fixture")
    config = tmp_path / "Makefile"
    config.write_text(".PHONY: 1_synth\n1_synth:\n\ttrue\n")
    phases = impl.physical_phases("test", "demo")

    def execute_fixture(tech, config, work, log, target, jobs):
        """Run the real no-output fixture target without an EDA claim."""
        native([make, "-f", config, target], work, log)

    monkeypatch.setattr(impl, "execute_orfs", execute_fixture)
    with pytest.raises(ValueError, match="missing or empty native artifact"):
        impl.run_physical(None, config, tmp_path, 1, phases)
    assert phases[0]["status"] == "FAILED"
    assert all(phase["status"] == "PENDING" for phase in phases[1:])
