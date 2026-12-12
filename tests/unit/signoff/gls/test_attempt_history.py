"""Check read-only attribution of historical native GLS timings."""
import json
import os

from flexsoc.tasks.signoff.gls.diagnostics import inspect_attempts, verilator_phases


def test_attempt_history(tmp_path):
    """Use only unique process measurements tied to preserved absolute logs."""
    folder = tmp_path / "signoff/post_syn/tlul/gls/smoke"
    attempt = folder / "attempts/0001"
    attempt.mkdir(parents=True)
    compile_log = attempt / "compile.log"
    sim_log = attempt / "sim.log"
    compile_log.write_text("native compiler fixture")
    sim_log.write_text("native simulator fixture")
    (attempt / "qor.json").write_text(json.dumps({"status": "PASS", "build_profile": "fast_build", "build_jobs": 2}))
    logs = tmp_path / ".fx/logs"
    logs.mkdir(parents=True)
    metric = logs / "gls-one-metrics.json"
    data = {"stage": "gls", "build_written_bytes": 1024, "processes": [
        {"logs": [str(compile_log)], "elapsed_seconds": 10.5, "returncode": 0},
        {"logs": [str(sim_log)], "elapsed_seconds": 1.5, "returncode": 0},
    ]}
    metric.write_text(json.dumps(data))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    row, = inspect_attempts(tmp_path, folder)
    assert row["measurement"] == "OBSERVED" and row["compile_s"] == 10.5
    assert row["simulation_s"] == 1.5 and row["build_written_bytes"] == 1024
    assert row["profile"] == "fast_build" and row["models_s"] is None
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    duplicate = logs / "gls-two-metrics.json"
    duplicate.write_text(json.dumps(data))
    row, = inspect_attempts(tmp_path, folder)
    assert row["measurement"] == "AMBIGUOUS" and row["compile_s"] is None
    duplicate.unlink()
    # Simulate a later overwrite of the attempt without new process telemetry.
    later = metric.stat().st_mtime_ns + 1_000_000_000
    os.utime(compile_log, ns=(later, later))
    row, = inspect_attempts(tmp_path, folder)
    assert row["measurement"] == "UNAVAILABLE" and row["compile_s"] is None


def test_interrupted_attempt(tmp_path):
    """An incomplete attempt is visible without inventing functional success."""
    folder = tmp_path / "gls"
    attempt = folder / "attempts/0002"
    attempt.mkdir(parents=True)
    (attempt / "qor.json").write_text("{")
    (attempt / "compile.log").write_text("interrupted")
    row, = inspect_attempts(tmp_path, folder)
    assert row["status"] is None and row["measurement"] == "UNAVAILABLE"
    assert row["logs"]["compile"] == str(attempt / "compile.log")


def test_history_cli(tmp_path, monkeypatch, capsys):
    """Use the real CLI scope and include diagnostics without requiring native tools."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    monkeypatch.setenv("FLEXSOC_WS", str(tmp_path / "run"))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--name", "demo", "--isolated"]) == 0
    capsys.readouterr()
    attempt = tmp_path / "run/signoff/post_syn/tlul/gls/smoke/attempts/0001"
    attempt.mkdir(parents=True)
    (attempt / "compile.log").write_text("interrupted")
    args = ["gls", "--show", "--itf", "tlul", "--test", "smoke", "--isolated"]
    assert cli([*args, "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "NOT_RUN"
    assert result["observed_attempts"][0]["attempt"] == str(attempt)
    assert cli(args) == 0
    assert "GLS attempt history" in capsys.readouterr().out


def test_verilation_report(tmp_path):
    """Parse the pinned native summary without treating bld as external Make time."""
    path = tmp_path / "compile.log"
    report = ("- Verilator: Built from 0.045 MB sources in 3 modules, into 0.035 MB in 9 C++ files needing 0.000 MB\n"
              "- Verilator: Walltime 6.064 s (elab=0.001, cvt=0.004, bld=6.055); cpu 0.011 s on 2 threads; allocated 217.652 MB\n")
    path.write_text(report)
    assert verilator_phases(path) == {"status": "OBSERVED", "wall_s": 6.064,
        "elaboration_s": 0.001, "conversion_s": 0.004, "internal_build_s": 6.055, "cpp_files": 9}
    path.write_text(report * 2)
    assert verilator_phases(path) == {"status": "AMBIGUOUS"}
    path.write_text("partial native output")
    assert verilator_phases(path) == {"status": "UNAVAILABLE"}


def test_remaining_make_time(tmp_path):
    folder = tmp_path / "gls"
    attempt = folder / "attempts/0001"
    attempt.mkdir(parents=True)
    log = attempt / "compile.log"
    log.write_text("- Verilator: Walltime 2.000 s (elab=0.5, cvt=1.5, bld=0.000); cpu 1.0 s on 1 threads; allocated 20 MB\n")
    metrics = tmp_path / ".fx/logs/gls-one-metrics.json"
    metrics.parent.mkdir(parents=True)
    metrics.write_text(json.dumps({"stage": "gls", "processes": [{"logs": [str(log)], "elapsed_seconds": 10.0}]}))
    row, = inspect_attempts(tmp_path, folder)
    assert row["remaining_make_s"] == 8.0
    assert row["verilation"]["internal_build_s"] == 0
    metrics.write_text(json.dumps({"stage": "gls", "processes": [{"logs": [str(log)], "elapsed_seconds": 1.0}]}))
    row, = inspect_attempts(tmp_path, folder)
    assert row["remaining_make_s"] is None
