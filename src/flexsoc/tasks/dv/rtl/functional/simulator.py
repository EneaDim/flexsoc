"""Execute a real Cocotb/Verilator attempt and interpret native observations."""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from flexsoc.executors.resources import worker_count
from flexsoc.executors.process import ExecutionContext, file_bytes, tree_bytes
from flexsoc.executors.command_log import append_external
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import Filelist, FilelistResult
from .contract import RTLTestsResult
from .verification import RTLVerification


class Simulator:
    """Own a native simulation attempt and its measured artifacts."""

    def __init__(self, verification: RTLVerification):
        """Bind the explicit verified execution inputs without running tools."""
        self.verification = verification

    def execute_test(self, top: str, interface: str, target: Path, scenario_dir: Path,
                     outputs: tuple[Path, ...], test: str, *, parameters: dict[str, int], coverage: bool,
                     filelist: Filelist, closure: FilelistResult,
                     input_hashes: dict[str, str]) -> RTLTestsResult:
        """Run one existing Cocotb scenario with the scaffolded Verilator Makefile."""
        makefile = target / "Makefile"
        if makefile.is_symlink() or not makefile.is_file():
            raise FileNotFoundError(f"missing Cocotb Makefile: {makefile}")
        makefile_text = makefile.read_text(encoding="utf-8")
        if ("$(FLEXSOC_FILELIST)" not in makefile_text or "$(FLEXSOC_TB_SOURCE)" not in makefile_text):
            raise ValueError("TB Makefile must use explicit execution inputs; run fx tb --setup --force and --validate")
        output = target.parent.parent / "results" / test
        if output.is_symlink() or output.parent.is_symlink():
            raise ValueError(f"unsafe TB results directory: {output}")
        output.mkdir(parents=True, exist_ok=True)
        log, report, record = (output / name for name in ("sim.log", "results.xml", "run.json"))
        wave = output / "wave.fst"
        if any(path.is_symlink() for path in (log, report, record, wave)):
            raise ValueError("unsafe TB result path")
        # Never reuse yesterday's JUnit result for a new invocation.
        report.unlink(missing_ok=True)
        wave.unlink(missing_ok=True)
        database = output / "coverage.dat"
        if database.is_symlink():
            raise ValueError(f"unsafe coverage path: {database}")
        # A new attempt supersedes the previous result, including runtime artifacts.
        for name in ("config.json", "control.jsonl"):
            path = output / name
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError(f"unsafe simulation artifact: {path}")
            path.unlink(missing_ok=True)
        for name in ("inputs", "requested", "applied", "accepted", "expected", "actual"):
            path = output / name
            if path.is_symlink() or (path.exists() and not path.is_dir()):
                raise ValueError(f"unsafe vector directory: {path}")
            if path.is_dir():
                shutil.rmtree(path)
        database.unlink(missing_ok=True)
        # A relocated workspace or changed RTL closure must not reuse a
        # simulator binary compiled from a different set of source paths.
        build_identity = (sorted(parameters.items()), filelist.digest(filelist.manifest),
                          closure.native_lines, filelist.digest(target / (top + "_tb.sv")),
                          filelist.digest(makefile), self.verification.request.waves)
        build_key = hashlib.sha256(repr(build_identity).encode()).hexdigest()[:16]
        jobs = worker_count()
        argv = ("make", f"-j{jobs}", "SIM=verilator", f"TEST_NAME={test}",
                f"COCOTB_RESULTS_FILE={report}", f"WAVE_FILE={wave if self.verification.request.waves else ''}",
                "WAVE_FORMAT=fst", f"WAVES={int(self.verification.request.waves)}", f"SEED={self.verification.request.seed}",
                f"FLEXSOC_REGMAP={self.verification.regmap}", f"FLEXSOC_ARTIFACTS={output}",
                f"SIM_BUILD={output / ('build-coverage' if coverage else 'build') / build_key}",
                *(("HDL_COVERAGE=1", f"COVERAGE_FILE={database}") if coverage else ("HDL_COVERAGE=0",)),
                "PARAMETERS=" + " ".join(f"{name}={value}" for name, value in parameters.items()))
        started = time.monotonic()
        with filelist.native_filelist() as native:
            argv += (f"FLEXSOC_FILELIST={native}", f"FLEXSOC_TB_SOURCE={target / (top + '_tb.sv')}")
            captured, exit_code, timed_out = self._run_simulator(argv, target, log, self.verification.request.timeout_s)
        process_seconds = time.monotonic() - started
        cases: list[tuple[str, str, str]] = []
        status = "FAIL"
        reason = ""
        if report.is_file():
            try:
                xml = ET.parse(report).getroot()
                suites = [xml] if xml.tag == "testsuite" else xml.findall(".//testsuite")
                for item in xml.findall(".//testcase"):
                    failure = item.find("failure")
                    if failure is None:
                        failure = item.find("error")
                    skipped = item.find("skipped")
                    outcome = "FAILED" if failure is not None else "NOT_RUN" if skipped is not None else "PASS"
                    marker = failure if failure is not None else skipped
                    message = ""
                    if marker is not None:
                        message = (marker.get("message") or "").strip()
                        if not message:
                            message = next((line.strip() for line in (marker.text or "").splitlines()
                                            if line.strip()), "")
                    cases.append((item.get("name", "unnamed"), outcome, message))
                if not cases:
                    reason = "JUnit contains no testcases"
                elif any(outcome != "PASS" for _, outcome, _ in cases):
                    reason = "JUnit contains failed or skipped tests"
                elif any(int(suite.attrib.get(key, "0")) for suite in suites
                         for key in ("failures", "errors")):
                    reason = "JUnit reports failures or errors"
                elif exit_code == 0:
                    status = "PASS"
            except (ET.ParseError, ValueError) as exc:
                reason = f"Invalid JUnit report: {exc}"
        else:
            reason = "No JUnit report produced"
        if exit_code != 0:
            reason = f"Verilator/Make exited with code {exit_code}" + (f"; {reason}" if reason else "")
        activity = self.execution_counts(captured)
        if status == "PASS" and (activity[0] is None or activity[0] <= 0 or
                                 activity[1] is None or activity[1] <= 0 or
                                 activity[2] != 0):
            status = "FAIL"
            reason = "TB did not report applied inputs and executed output checks"
        if timed_out:
            status = "TIMEOUT"
        if status == "PASS" and not self.verification.request.waves and wave.is_file() and wave.stat().st_size:
            status, reason = "FAIL", "Authored testbench produced a waveform despite --no-waves"
        if status == "PASS":
            try:
                trace = (output / "control.jsonl").read_text(encoding="utf-8").splitlines()
                if not (output / "config.json").is_file() or not trace or json.loads(trace[-1]).get("status") != "PASS":
                    raise ValueError("runtime did not finalize artifacts")
            except (OSError, ValueError, TypeError) as exc:
                status, reason = "FAIL", f"Incomplete runtime artifacts: {exc}"
        if coverage and status == "PASS" and (
                not database.is_file() or database.is_symlink() or not database.stat().st_size):
            status = "FAIL"
            reason = "Verilator did not produce a nonempty coverage database"
        diagnostic = self.verification.log_excerpt(log.read_text(encoding="utf-8", errors="replace")) if status != "PASS" else ()
        metrics = self.measure_execution(output, process_seconds)
        metrics.update(build_jobs=jobs, seed=self.verification.request.seed, coverage=coverage, simulator="verilator",
                       timeout_seconds=self.verification.request.timeout_s, execution_seconds=time.monotonic() - started)
        # Cocotb reports JUnit; Verilator instruments optional code coverage.
        # Readers consume this JSON without calling Make or Verilator again.
        record.write_text(json.dumps({
            "top": top, "interface": interface, "backend": "cocotb", "test": test,
            "simulator": "verilator", "coverage": coverage, "waves": self.verification.request.waves,
            "coverage_database": str(database) if coverage and database.is_file() else None,
            "status": status, "exit_code": exit_code, "metrics": metrics,
            "command": list(argv), "inputs": input_hashes, "parameters": parameters,
            "seed": self.verification.request.seed, "attempt": uuid.uuid4().hex,
            "runtime_sources_sha256": {name: EvidenceStore(self.verification.run_dir).sha256(Path(__file__).with_name(name))
                               for name in ("tests.py", "scenario.py", "runtime.py", "simulator.py", "verification.py", "contract.py")},
            "local_support_sha256": {
                p.relative_to(self.verification.root).as_posix(): EvidenceStore(self.verification.run_dir).sha256(p)
                for p in self.verification.source_files() if p.is_relative_to(self.verification.root / "support")
            },
            "runtime_artifacts": [p.relative_to(output).as_posix() for p in
                                  (output / "config.json", output / "control.jsonl",
                                   *(p for category in ("inputs", "requested", "applied", "accepted", "expected", "actual")
                                     for p in sorted((output / category).glob("*")))) if p.is_file()],
            "log": str(log), "report": str(report) if report.is_file() else None,
            "wave": str(wave) if wave.is_file() and wave.stat().st_size else None,
            "reason": reason, "diagnostic": list(diagnostic),
            "inputs_applied": activity[0], "checks_executed": activity[1],
            "checks_failed": activity[2], "transactions_completed": activity[3],
            "cases": [{"case": name, "status": state, "reason": message}
                      for name, state, message in cases],
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return RTLTestsResult(top, "run", interface, "cocotb", target,
                        outputs, status, test, log, report if report.is_file() else None,
                        exit_code, reason, diagnostic, tuple(cases),
                        wave if wave.is_file() and wave.stat().st_size else None,
                        scenario_results=self.verification.scenario_statuses(scenario_dir, target),
                        inputs_applied=activity[0], checks_executed=activity[1],
                        checks_failed=activity[2], transactions_completed=activity[3], metrics=metrics)

    @staticmethod
    def _run_simulator(argv: tuple[str, ...], target: Path, log: Path,
                       timeout: float) -> tuple[str, int, bool]:
        """Keep the real Make/Verilator output readable throughout the attempt.

        Use the existing process observer; stdout and stderr share one native
        transcript. Even if interrupted, the already-written log is retained.
        """
        timed_out = False
        exit_code = -1
        with log.open("w", encoding="utf-8") as stream:
            try:
                completed = ExecutionContext.current().processes.run(argv, cwd=target, timeout=timeout,
                                        stdout=stream, stderr=subprocess.STDOUT,
                                        env={**os.environ, "PYTHONUNBUFFERED": "1"}, check=False)
                exit_code = completed.returncode
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                stream.write(f"\n{exc}\n")
            except OSError as exc:
                stream.write(f"\n{exc}\n")
        captured = log.read_text(encoding="utf-8", errors="replace")
        append_external(argv, exit_code, captured, "")
        return captured, exit_code, timed_out

    @staticmethod
    def measure_execution(output: Path, process_seconds: float) -> dict:
        """Measure produced artifacts and observed counters, even after a failure.

        The run record itself and later viewer/report files are excluded from
        the result payload size. Compilation directories are reported separately.
        An absent runtime trace does not imply zero transactions.
        """
        metrics = {"process_seconds": process_seconds, "artifact_bytes": {}, "vectors": {}}
        for name in ("sim.log", "results.xml", "wave.fst", "coverage.dat", "config.json", "control.jsonl"):
            path = output / name
            if path.is_file() and not path.is_symlink():
                metrics["artifact_bytes"][name] = path.stat().st_size
        for category in ("inputs", "requested", "applied", "accepted", "expected", "actual"):
            directory = output / category
            if not directory.is_dir() or directory.is_symlink():
                continue
            paths = [path for path in directory.iterdir()
                     if not path.is_symlink() and path.is_file() and path.suffix in {".vec", ".jsonl"}]
            counts = {}
            for path in sorted(paths):
                with path.open("rb") as stream:
                    counts[path.stem] = sum(1 for line in stream if line.strip())
            metrics["vectors"][category] = counts
            metrics["artifact_bytes"][category] = file_bytes(paths)
        metrics["results_bytes"] = sum(metrics["artifact_bytes"].values())
        metrics["build_bytes"] = sum(tree_bytes(output / name) for name in ("build", "build-coverage"))
        trace = output / "control.jsonl"
        if trace.is_file() and not trace.is_symlink():
            last = None
            csr = 0
            try:
                with trace.open(encoding="utf-8") as stream:
                    for line in stream:
                        last = json.loads(line)
                        csr += last.get("op") in {"csr_read", "csr_write"}
                if last is not None:
                    metrics.update(simulation_time_ps=last["time_ps"], csr_operations=csr,
                                   trace_complete=last.get("op") == "complete")
                    if last.get("op") == "complete":
                        metrics["scoreboard"] = last.get("scoreboard", {})
            except (OSError, ValueError, TypeError, KeyError):
                metrics["trace_complete"] = False
        return metrics

    @staticmethod
    def execution_counts(log: str) -> tuple[int | None, int | None, int | None, int | None]:
        """Extract actual simulator activity counters from canonical TB log markers."""
        def last(pattern: str) -> int | None:
            """Read the last matching observed counter, never assume a missing one is zero."""
            values = re.findall(pattern, log)
            return int(values[-1]) if values else None

        applied = last(r"\[TB\]\[INPUTS\] applied=(\d+)")
        checked = last(r"\[TB\]\[CHECKS\] executed=(\d+)")
        failed = last(r"\[TB\]\[CHECKS\] executed=\d+ failed=(\d+)")
        completed = last(r"\[TB\]\[TRANSACTIONS\] completed=(\d+)")
        return applied, checked, failed, completed
