"""Measure real processes and report only recorded or explicitly unrun data."""
from __future__ import annotations

import json
import subprocess
import sys

from flexsoc.executors.process import ExecutionContext, snapshot_files, written_sizes
from flexsoc.interfaces.cli.output import progress_mode
from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.dv.rtl.functional.simulator import Simulator
from scripts.run_ip_flow import seed_fixture


def test_real_process_metrics_and_output_modes(tmp_path, capsys):
    """Execute real children and verify measured completion, including failure."""
    before = snapshot_files(tmp_path)
    with progress_mode("plain") as events:
        result = ExecutionContext.current().processes.run([sys.executable, "-c", "from pathlib import Path; Path('result').write_bytes(b'123')"],
                             cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == 0
        result = ExecutionContext.current().processes.run([sys.executable, "-c", "raise SystemExit(7)"],
                             cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == 7
    assert [event["returncode"] for event in events] == [0, 7]
    assert all(event["elapsed_seconds"] > 0 for event in events)
    captured = capsys.readouterr()
    assert not captured.out and "exit=7" in captured.err and "elapsed=" in captured.err
    assert "\x1b[" not in captured.err
    assert written_sizes(before, snapshot_files(tmp_path))["written_bytes"] == 3
    with progress_mode("silent"):
        ExecutionContext.current().processes.run([sys.executable, "-c", "pass"], capture_output=True, text=True)
    assert capsys.readouterr().err == ""


def test_report_unrun_is_not_pass_and_readers_do_not_write(tmp_path, capsys, monkeypatch):
    """Generate an HTML snapshot from actual authored sources, with no simulation."""
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    seed_fixture(run, "single", "dv/rtl/functional")
    functional = run / "dv/rtl/functional"
    assert cli(["rtest", "--show", "--itf", "axi_lite", "--test", "smoke"]) == 0
    assert not (functional / "reports").exists()
    assert cli(["rtest", "--report", "--itf", "axi_lite", "--test", "smoke"]) == 0
    report = functional / "reports/axi_lite/scenario-smoke.html"
    text = report.read_text()
    assert "No recorded execution" in text and "NOT_RUN" in text
    assert "--orange: #ff9b3d" in text and "--blue: #64c9ff" in text
    assert 'class="PASS"' not in text
    assert not (functional / "interfaces/axi_lite/results").exists()
    assert "JUnit test cases" not in capsys.readouterr().out
    evidence = run / ".fx/evidence/dv/rtl/reports/axi_lite/scenario-smoke/evidence.json"
    assert report.relative_to(run).as_posix() in json.loads(evidence.read_text())["outputs"]
    old = report.read_bytes()
    assert cli(["rtest", "--show", "--itf", "axi_lite", "--test", "smoke"]) == 0
    assert report.read_bytes() == old


def test_measurement_without_trace_is_not_zero_transactions(tmp_path):
    """A compilation failure may have a log and build but no runtime counters."""
    (tmp_path / "sim.log").write_text("compiler failure\n")
    build = tmp_path / "build"
    build.mkdir()
    (build / "object").write_bytes(b"abc")
    metrics = Simulator.measure_execution(tmp_path, 0.1)
    assert metrics["results_bytes"] == (tmp_path / "sim.log").stat().st_size
    assert metrics["build_bytes"] == 3
    assert "simulation_time_ps" not in metrics and metrics["vectors"] == {}


def test_simulator_transcript_is_live(tmp_path):
    """A real child writes both streams while still running, not after exit."""
    from concurrent.futures import ThreadPoolExecutor
    import time

    log = tmp_path / "sim.log"
    marker = tmp_path / "release"
    command = (sys.executable, "-c", "import sys, time; from pathlib import Path\n"
               "print('compile started'); print('native diagnostic', file=sys.stderr)\n"
               "while not Path('release').exists(): time.sleep(0.01)\n"
               "print('finished'); sys.exit(7)")
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(Simulator._run_simulator, command, tmp_path, log, 10)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                text = log.read_text() if log.exists() else ""
                if "compile started" in text and "native diagnostic" in text:
                    break
                time.sleep(0.02)
            else:
                raise AssertionError("native log did not become readable during execution")
            assert not future.done()
        finally:
            marker.touch()
        captured, code, timed_out = future.result(timeout=10)
    assert code == 7 and not timed_out
    assert "finished" in captured and captured == log.read_text()


def test_simulator_transcript_retained_on_timeout(tmp_path):
    """Keep actual child output and the timeout reason, with no synthetic PASS."""
    log = tmp_path / "sim.log"
    log.write_text("previous attempt\n")
    command = (sys.executable, "-c", "import time; print('started'); time.sleep(10)")
    captured, code, timed_out = Simulator._run_simulator(command, tmp_path, log, 1)
    assert timed_out and code == -1
    assert "started" in captured and "timed out" in captured
    assert "previous attempt" not in captured and captured == log.read_text()


def test_progress_on_real_pseudoterminal(tmp_path):
    """Use a real terminal and real child process, not a mocked spinner."""
    import errno
    import os
    import pty
    master, slave = pty.openpty()
    environment = dict(os.environ, TERM="xterm-256color")
    environment.pop("NO_COLOR", None)
    code = ("import sys; from flexsoc.executors.process import ExecutionContext\n"
            "from flexsoc.interfaces.cli.output import progress_mode\n"
            "with progress_mode('rich', 'syn / tlul'):\n"
            f"    with open({str(tmp_path / 'native.log')!r}, 'w') as stream:\n"
            "        ExecutionContext.current().processes.run([sys.executable, '-c', \"import time; print('native-only-marker', flush=True); time.sleep(0.35)\"], stdout=stream, phase='RTL elaboration')\n"
            "    with ExecutionContext.current().processes.batch('batch', 2) as batch:\n"
            "        ExecutionContext.current().processes.run([sys.executable, '-c', 'import time; time.sleep(0.35)'])\n"
            "        ExecutionContext.current().processes.run([sys.executable, '-c', 'raise SystemExit(1)'])\n"
            "        batch.status = 'PASS'\n"
            "        batch.findings = 1\n")
    child = subprocess.Popen([sys.executable, "-c", code], stdout=slave, stderr=slave, env=environment)
    os.close(slave)
    chunks = []
    try:
        while True:
            try:
                chunk = os.read(master, 8192)
            except OSError as exc:
                if exc.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(master)
        child.wait(timeout=10)
    output = b"".join(chunks).decode(errors="replace")
    assert child.returncode == 0 and "RTL elaboration" in output and " s" in output
    assert "\x1b[" in output and "✓" in output and "exit=0" not in output
    assert "PASS · 2/2 calls; findings=1" in output
    assert "exit=1" not in output and "✗" not in output
    assert "FLEXSOC" in output and "RTL elaboration" in output
    assert str(tmp_path / "native.log") in output.replace("\r", "").replace("\n", "")
    assert "native-only-marker" not in output
    assert (tmp_path / "native.log").read_text().strip() == "native-only-marker"


def test_command_completion_real_execution_and_json(tmp_path, capsys, monkeypatch):
    """Run a real pytest process through fx; preserve measured failures and JSON."""
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo", "--plain"]) == 0
    assert "COMPLETED" in capsys.readouterr().err
    assert cli(["model", "--setup", "--plain"]) == 0
    assert cli(["mtest", "--setup", "--plain"]) == 0
    capsys.readouterr()
    tests = run / "dv/model/demo_model_tests.py"
    tests.write_text("def test_value():\n    assert 2 + 3 == 5\n")
    assert cli(["mtest", "--run", "--plain"]) == 0
    output = capsys.readouterr()
    assert "mtest · COMPLETED" in output.err and "Artifacts written" in output.err
    assert "Exit code: 0" in output.err and "\x1b[" not in output.err
    metrics = list((run / ".fx/logs").glob("mtest-*-metrics.json"))
    assert len(metrics) == 1
    data = json.loads(metrics[0].read_text())
    assert data["exit_code"] == 0 and data["elapsed_seconds"] > 0
    assert data["written_bytes"] > 0 and data["processes"][0]["returncode"] == 0
    assert str(metrics[0].relative_to(run)) in output.err
    tests.write_text("def test_value():\n    assert 2 + 3 == 6\n")
    assert cli(["mtest", "--run", "--plain"]) == 2
    output = capsys.readouterr()
    assert "mtest · FAILED" in output.err and "Exit code: 2" in output.err
    assert "Tool status" in output.err
    assert cli(["mtest", "--run", "--json"]) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["status"] == "FAILED" and not output.err
    metrics = list((run / ".fx/logs").glob("mtest-*-metrics.json"))
    assert len(metrics) == 3
    assert sorted(json.loads(path.read_text())["exit_code"] for path in metrics) == [0, 2, 2]


def test_rich_completion_on_real_terminal(tmp_path):
    """A true PTY renders the completion panel; NO_COLOR suppresses it."""
    import errno
    import os
    import pty

    for no_color in (False, True):
        master, slave = pty.openpty()
        env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor")
        env.pop("NO_COLOR", None)
        if no_color:
            env["NO_COLOR"] = "1"
        command = [sys.executable, "-m", "flexsoc.interfaces.cli.main", "config", "--init",
                   "--ws", str(tmp_path / str(no_color)), "--name", "demo", "--rich"]
        child = subprocess.Popen(command, stdout=slave, stderr=slave, env=env)
        os.close(slave)
        chunks = []
        try:
            while True:
                try:
                    chunk = os.read(master, 8192)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                chunks.append(chunk)
        finally:
            os.close(master)
            child.wait(timeout=10)
        text = b"".join(chunks).decode(errors="replace")
        assert child.returncode == 0 and "COMPLETED" in text and "Elapsed" in text
        assert ("\x1b[" in text) is not no_color


def test_executor_can_run_without_terminal_dependencies():
    """An API-side process runs silently and never loads CLI or Rich modules."""
    code = """
import sys
from flexsoc.executors.process import ExecutionContext
with ExecutionContext().activate() as context:
    events = context.processes.observed
    result = ExecutionContext.current().processes.run([sys.executable, '-c', 'raise SystemExit(7)'], capture_output=True)
assert result.returncode == events[0]['returncode'] == 7
assert not any(name == 'rich' or name.startswith(('rich.', 'flexsoc.interfaces.cli'))
               for name in sys.modules)
"""
    child = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert child.returncode == 0, child.stderr
    assert not child.stdout and not child.stderr


def test_coverage_activity_labels_and_measured_bars():
    """Separate the two tool operations and render measured counts without closure claims."""
    from flexsoc.interfaces.cli.activity import native_activity
    from flexsoc.interfaces.cli.output import render_metric_table, output_mode
    assert native_activity(("verilator_coverage", "--write", "merged.dat"), None, "coverage", "run") == (
        "Merge coverage databases", "Verilator Coverage")
    assert native_activity(("verilator_coverage", "--annotate", "annotated"), None, "coverage", "run") == (
        "Annotate source coverage", "Verilator Coverage")
    with output_mode("plain"):
        result = render_metric_table("Coverage", [("branch", 1, 4, 25.0), ("line", 0, 0, None)])
    assert "25.00%" in result and "—" in result and "PASS" not in result and "\x1b" not in result


def test_coverage_metrics_on_narrow_and_wide_terminal():
    """Never ellipsize numeric coverage values on a real terminal."""
    import errno
    import fcntl
    import os
    import pty
    import struct
    import termios

    env = dict(os.environ, TERM="xterm-256color")
    env.pop("NO_COLOR", None)
    code = ("from flexsoc.interfaces.cli.output import render_metric_table; "
            "print(render_metric_table('Coverage', [('TOTAL', 22775, 46834, 48.63)]))")
    for width in (40, 100):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, width, 0, 0))
        child = subprocess.Popen([sys.executable, "-c", code], stdout=slave, stderr=slave, env=env)
        os.close(slave)
        chunks = []
        try:
            while True:
                try:
                    chunk = os.read(master, 8192)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                chunks.append(chunk)
        finally:
            os.close(master)
            child.wait(timeout=10)
        output = b"".join(chunks).decode()
        assert child.returncode == 0 and "48.63%" in output
        assert ("━" in output) == (width == 100)
        assert ("\x1b[" in output) == (width == 100)


def test_process_batch_retains_native_codes_and_task_outcome(capsys):
    """Group real child processes without deriving a technical result from exit codes."""
    from flexsoc.executors.process import ExecutionContext

    with progress_mode("plain") as events:
        with ExecutionContext.current().processes.batch("review / inputs", 2) as batch:
            first = ExecutionContext.current().processes.run([sys.executable, "-c", "print('diagnostic')"], capture_output=True, text=True)
            second = ExecutionContext.current().processes.run([sys.executable, "-c", "raise SystemExit(1)"], capture_output=True)
            assert first.stdout.strip() == "diagnostic" and second.returncode == 1
            batch.status = "PASS"
            batch.findings = 1
        with ExecutionContext.current().processes.batch("incomplete / inputs", 2) as batch:
            result = ExecutionContext.current().processes.run([sys.executable, "-c", "raise SystemExit(7)"], capture_output=True)
            assert result.returncode == 7
            batch.status = "FAILED"
    assert [event["returncode"] for event in events] == [0, 1, 7]
    assert [event["batch"] for event in events] == ["review / inputs"] * 2 + ["incomplete / inputs"]
    output = capsys.readouterr().err
    assert output.count("review / inputs: PASS; calls=2/2; findings=1") == 1
    assert "incomplete / inputs: FAILED; calls=1/2" in output
    assert "exit=1" not in output and "exit=7" not in output
    with progress_mode("silent") as events:
        with ExecutionContext.current().processes.batch("silent", 1) as batch:
            result = ExecutionContext.current().processes.run([sys.executable, "-c", "pass"], capture_output=True)
            assert result.returncode == 0
            batch.status = "PASS"
    assert events[0]["returncode"] == 0 and not capsys.readouterr().err


def test_shared_log_inspection(tmp_path, capsys, monkeypatch):
    """Inspect an actual native command transcript without rerunning or writing files."""
    from flexsoc.executors.command_log import log_invocation

    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--name", "demo", "--isolated"]) == 0
    native = run / "native.log"
    with log_invocation(["syn", "--run", "--itf", "tlul"]) as transcript:
        with progress_mode("plain") as events:
            with native.open("w") as stream:
                result = ExecutionContext.current().processes.run(
                    [sys.executable, "-c", "print('real native output')"], stdout=stream)
            assert result.returncode == 0 and events[0]["logs"] == [str(native)]
            ExecutionContext.current().processes.run(
                [sys.executable, "-c", "print('captured native output')"], capture_output=True)
    capsys.readouterr()
    before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    assert cli(["syn", "--show", "--itf", "tlul", "--log"]) == 0
    output = capsys.readouterr().out
    assert str(native) in output and "captured native output" in output
    assert native.read_text().strip() == "real native output"
    assert cli(["syn", "--run", "--log"]) == 2
    assert cli(["syn", "--itf", "reg_iface", "--log"]) == 1
    assert transcript in before
    assert {p: p.read_bytes() for p in run.rglob("*") if p.is_file()} == before


def test_native_phase_and_no_automatic_log_tail(tmp_path, capsys):
    """Expose measured phase metadata without printing native log contents."""
    log = tmp_path / "native.log"
    with progress_mode("plain", "syn / tlul") as events:
        with log.open("w") as stream:
            ExecutionContext.current().processes.run(
                [sys.executable, "-c", "print('private native diagnostic')"], stdout=stream,
                phase="RTL elaboration")
    captured = capsys.readouterr()
    assert "RTL elaboration" in captured.err and "exit=0" in captured.err
    assert "private native diagnostic" not in captured.err
    assert log.read_text().strip() == "private native diagnostic"
    assert events[0]["phase"] == "RTL elaboration"


def test_python_task_activity_on_real_terminal():
    """Observe real Python execution through LocalExecutor with no EDA invocation."""
    import errno
    import os
    import pty

    master, slave = pty.openpty()
    environment = dict(os.environ, TERM="xterm-256color")
    environment.pop("NO_COLOR", None)
    code = ("import time\n"
            "from flexsoc.tasks.base import InternalTask\n"
            "from flexsoc.executors.local import LocalExecutor\n"
            "from flexsoc.interfaces.cli.output import progress_mode\n"
            "class StructuralTask(InternalTask):\n"
            "    def run(self):\n"
            "        time.sleep(0.35)\n"
            "        return sum(range(1000))\n"
            "with progress_mode('rich', 'graph / tlul', 'run') as events:\n"
            "    assert LocalExecutor().execute(StructuralTask()) == 499500\n"
            "    assert not events\n")
    child = subprocess.Popen([sys.executable, "-c", code], stdout=slave, stderr=slave, env=environment)
    os.close(slave)
    chunks = []
    try:
        while True:
            try:
                chunk = os.read(master, 8192)
            except OSError as exc:
                if exc.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(master)
        child.wait(timeout=10)
    output = b"".join(chunks).decode(errors="replace")
    assert child.returncode == 0 and "Run Structural" in output and "Python" in output
    assert "FLEXSOC" in output and "exit=0" not in output


def test_compact_completion_retains_partial_coverage(monkeypatch):
    """Compact human completion never hides deferred proof or technical failures."""
    from flexsoc.interfaces.cli import output

    monkeypatch.setattr(output, "terminal_color", lambda *args: True)
    text = output.render_completion("asic/single", False,
        [("Elapsed", "2.0 s"), ("Exit code", 1), ("Coverage", "PARTIAL — EQY deferred"),
         ("Deferred analyses", "post_syn/eqy"), ("Tool status (raw exit)", "sta: exit=-9")])
    assert "PARTIAL" in text and "post_syn/eqy" in text and "exit=-9" in text
    assert "FAILED" in text and "╭" not in text


def test_plain_progress_prints_full_native_log(tmp_path, capsys, monkeypatch):
    """The observer prints the actual caller-owned log even from another CWD."""
    monkeypatch.chdir(tmp_path)
    log = tmp_path / "native.log"
    with progress_mode("plain"), log.open("w") as stream:
        ExecutionContext.current().processes.run([sys.executable, "-c", "print('hello')"], stdout=stream)
    assert f"Log: {log}" in capsys.readouterr().err
    assert log.read_text().strip() == "hello"
