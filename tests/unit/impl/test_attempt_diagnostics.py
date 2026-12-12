"""Exercise raw diagnostics from an interrupted ORFS attempt, not EDA results."""
import json

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.impl.diagnostics import inspect_latest_attempt


def test_interrupted_attempt_is_visible_without_result(tmp_path, capsys):
    """Read the latest native logs with absolute paths and no Evidence mutation."""
    run = tmp_path / "workspace"
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--name", "demo", "--ws", str(run), "--isolated"]) == 0
    assert cli(["impl", "--setup", "--itf", "tlul", "--ws", str(run), "--isolated"]) == 0
    capsys.readouterr()
    stage = run / "impl/tlul"
    old = stage / "attempts/0001"
    old.mkdir(parents=True)
    work = stage / "attempts/0002"
    driver = work / "logs/driver/12-5_1_grt.log"
    driver.parent.mkdir(parents=True)
    driver.write_text("Elapsed time: 9:18.00[h:]min:sec. CPU time: user 100 sys 3 (99%). Peak memory: 104080KB.\n")
    route = work / "logs/sky130/demo/base/5_2_route.log"
    route.parent.mkdir(parents=True)
    global_log = route.with_name("5_1_grt.log")
    global_log.write_text("[INFO GRT-0096] Final congestion report:\nmet4 21148 9958 47.09% 0 / 1 / 1\nTotal 164581 93881 57.04% 0 / 1 / 1\n")
    route.write_text("[INFO DRT-0195] Start 0th optimization iteration.\n"
                     "[INFO DRT-0199]   Number of violations = 120.\n"
                     "[INFO DRT-0195] Start 1st optimization iteration.\n"
                     "[INFO DRT-0199] Number of violations = 31.\n"
                     "elapsed time = 00:31:25, memory = 1234.50 (MB).\n"
                     "[INFO DRT-0195] Start 2nd optimization iteration.\n")
    before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    args = ["impl", "--show", "--itf", "tlul", "--ws", str(run), "--isolated"]
    assert cli(args + ["--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "NOT_RUN"
    observed = result["observed_attempt"]
    assert observed["attempt"] == str(work)
    assert observed["scope"] == "RAW_NATIVE_LOGS_NOT_EVIDENCE"
    assert observed["driver_logs"] == [{"log": str(driver), "elapsed": "9:18.00", "peak_memory_kb": 104080}]
    assert observed["global_route"][0]["total"]["overflow"] == 1
    detailed = observed["detailed_route"][0]
    assert detailed["iterations"] == [{"iteration": 0, "violations": 120}, {"iteration": 1, "violations": 31}]
    assert detailed["last_started_iteration"] == 2 and not detailed["complete_message_seen"]
    assert detailed["last_resource_sample"] == {"elapsed": "00:31:25", "memory_mb": 1234.5}
    assert cli(args + ["--plain"]) == 0
    output = capsys.readouterr().out
    assert "not verified Evidence" in output and str(driver) in output and str(route) in output
    assert "Observed global routing overflow: 1" in output
    assert before == {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}


def test_missing_and_symlinked_logs_do_not_become_observations(tmp_path):
    """Never inspect redirected log trees or claim an absent route completed."""
    stage = tmp_path / "impl"
    assert inspect_latest_attempt(stage) == {}
    work = stage / "attempts/0001"
    (work / "logs/driver").mkdir(parents=True)
    outside = tmp_path / "outside.log"
    outside.write_text("[INFO DRT-0199] Number of violations = 0.\n")
    (work / "logs/driver/13-5_2_route.log").symlink_to(outside)
    result = inspect_latest_attempt(stage)
    assert result["driver_logs"] == result["detailed_route"] == []
