"""Build persistent functional traceability from source specifications and test results."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.spec.documents import SpecDocuments, qualification_gates


@dataclass(frozen=True)
class TraceRequest:
    """Select one trace operation within the active or explicit run."""

    action: str = "summary"
    run_dir: Path | None = None
    level: str = "L1"
    interface: str | None = None


@dataclass(frozen=True)
class TraceResult:
    """Describe actual linked outcomes and the trace report's Evidence."""

    status: str
    run_dir: Path
    report: Path
    rows: tuple[dict, ...]
    unmapped: tuple[str, ...]
    freshness: str
    integrity: str
    level: str = "L1"
    interface: str | None = None
    scenarios: dict | None = None
    issues: tuple[str, ...] = ()

    @property
    def scoped_rows(self) -> tuple[dict, ...]:
        """Select public allocation rows without changing the full audit inventory."""
        if self.level == "L1":
            return tuple({key: value for key, value in row.items() if key != "rtl_tests"}
                         for row in self.rows if row["level"] == "L1")
        return tuple(row for row in self.rows if row["level"] == "L2" or
                     (row["level"] == "L1" and row["rtl_tests"]))


class Trace:
    """Correlate authored allocations and actual sealed test results."""

    def __init__(self, request: TraceRequest):
        """Resolve the selected run while leaving its files unchanged."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        if (request.level == "L1" and request.interface is not None or
                request.level == "L2" and request.interface not in ("reg_iface", "tlul", "axi_lite") or
                request.level not in ("L1", "L2")):
            raise ValueError("L1 is common; L2 requires one explicit CSR interface")
        self.path = Workspace(self.run_dir).metadata / "trace" / "summary.json"
        if request.level == "L2":
            self.path = self.path.parent / "L2" / request.interface / "summary.json"
        if any(path.is_symlink() for path in (self.path, *self.path.parents)
               if path.is_relative_to(self.run_dir)):
            raise ValueError("unsafe trace path")

    def track(self, inputs: dict[str, Path], stage: str, state: str,
              required: str | None = None) -> str:
        """Observe an upstream record and its present artifact closure, even when stale."""
        evidence = EvidenceStore(self.run_dir)
        entry = evidence.inspect_one(stage)
        for name in (*entry.inputs, *entry.outputs, *entry.changes,
                     entry.record.relative_to(self.run_dir).as_posix(),
                     entry.record.with_suffix(".sha256").relative_to(self.run_dir).as_posix()):
            try:
                path = evidence.checked_file(name)
                if path.is_file():
                    inputs[name] = path
            except ValueError:
                continue
        if entry.state == "MISSING":
            return "NOT_RUN"
        if (entry.integrity != "VERIFIED" or entry.state != state or
                set(entry.changes) & set(entry.outputs) or required and required not in entry.outputs):
            return "INVALID"
        return "PASS" if entry.freshness == "CLEAN" else "STALE"

    def model_snapshot(self) -> tuple[dict, dict[str, Path]]:
        """Link available authored documents to verified current Model Tests."""
        spec = self.run_dir / "spec"
        source = SpecDocuments(spec).read()
        inputs = {path.relative_to(self.run_dir).as_posix(): path for path in source["files"]}
        evidence = EvidenceStore(self.run_dir)
        issues = source["issues"]
        key = "dv/model/results/summary.json"
        state = self.track(inputs, "dv/model", "RECORDED", key)
        observed, model_status = {}, state
        if state == "PASS":
            try:
                tests = evidence.read_json(inputs[key])
                if (tests.get("schema") != 1 or not isinstance(tests.get("cases"), dict) or
                        tests.get("status") not in ("PASS", "FAILED", "NOT_RUN")):
                    raise ValueError("invalid Model Tests result")
                observed = tests["cases"]
                model_status = tests.get("status", "NOT_RUN")
            except (OSError, ValueError, TypeError, KeyError) as exc:
                state = model_status = "INVALID"
                issues.append(str(exc))
        if model_status != "PASS":
            issues.append(f"Model Tests execution: {model_status}")
        rows, used = [], set()
        for name, item in source["testplan"].items():
            outcomes = {}
            for planned in item["model_cases"]:
                matching = {key: value for key, value in observed.items()
                            if key.split(":", 1)[-1] in (planned, f"test_model_case[{planned}]")}
                used.update(matching)
                values = list(matching.values())
                outcomes[planned] = (state if state != "PASS" else
                                     "NOT_RUN" if not values else
                                     "FAILED" if "FAILED" in values else
                                     "INVALID" if any(value not in ("PASS", "NOT_RUN") for value in values) else
                                     "NOT_RUN" if "NOT_RUN" in values else "PASS")
            tds = sorted({td for req in item["requirements"] for td in source["requirements_to_tds"].get(req, [])})
            rows.append({"testplan": name, "requirements": item["requirements"],
                         "cds": sorted({cds for td in tds for cds in source["tds_to_cds"].get(td, [])}),
                         "tds": tds, "level": item["level"], "model_cases": outcomes,
                         "rtl_tests": item["rtl_tests"],
                         **({"qualification_gates": item["qualification_gates"]} if "qualification_gates" in item else {})})
        planned_requirements = {req for row in rows for req in row["requirements"]}
        unplanned = sorted(set(source["requirements_to_tds"]) - planned_requirements)
        if unplanned:
            issues.append("unallocated requirements: " + ", ".join(unplanned))
        return {"schema": 1, "rows": rows, "unplanned_requirements": unplanned,
                "unmapped": sorted(set(observed) - used), "model_status": model_status, "issues": issues}, inputs

    def rtl_snapshot(self) -> tuple[dict, dict[str, Path]]:
        """Link authored allocations to sealed RTL executions without requiring L1 Trace."""
        from flexsoc.tasks.dv.rtl.functional.contract import RTLTestsRequest
        from flexsoc.tasks.dv.rtl.functional.verification import RTLVerification

        bus = self.request.interface
        model, inputs = self.model_snapshot()
        issues = list(model["issues"])

        try:
            verification = RTLVerification(RTLTestsRequest("summary", self.run_dir, interface=bus))
            names = verification.names() if verification.scenarios.exists() else ()
        except (OSError, ValueError, SyntaxError) as exc:
            names = ()
            issues.append(f"RTL scenario inventory: {exc}")
        for stage in ("dv/rtl/functional", f"dv/rtl/tb/{bus}/cocotb"):
            state = self.track(inputs, stage, "ACCEPTED")
            if state != "PASS":
                issues.append(f"{stage}: {state}")
        scenarios = {}
        for name in names:
            state = self.track(inputs, f"dv/rtl/functional/scenario/{name}", "ACCEPTED")
            path = f"dv/rtl/functional/interfaces/{bus}/results/{name}/run.json"
            execution = self.track(inputs, RTLVerification.execution_stage(bus, name), "RECORDED", path)
            if state == "PASS":
                state = execution
            if state == "PASS":
                try:
                    data = EvidenceStore.read_json(self.run_dir / path)
                except (OSError, ValueError):
                    data = None
                if not isinstance(data, dict) or (data.get("interface"), data.get("test")) != (bus, name):
                    state = "INVALID"
                elif data.get("status") in ("FAIL", "TIMEOUT"):
                    state = "FAILED" if data["status"] == "FAIL" else "TIMEOUT"
                elif (data.get("status") != "PASS" or data.get("exit_code") != 0 or
                      type(data.get("checks_executed")) is not int or data["checks_executed"] <= 0 or
                      data.get("checks_failed") != 0):
                    state = "INVALID"
            scenarios[name] = state
        if not names or any(state != "PASS" for state in scenarios.values()):
            issues.append("not all authored RTL scenarios have current passing executions with positive check counts")
        rows = []
        used = set()
        missing = []
        for row in model["rows"]:
            planned = row["rtl_tests"]
            outcomes = {name: scenarios.get(name, "NOT_RUN") for name in planned}
            used.update(planned)
            gates = row.get("qualification_gates", [])
            rows.append({**row, "rtl_results": outcomes,
                         **({"qualification_status": "DEFERRED_TO_QUALIFICATION"} if gates else {})})
            if ((row["level"] == "L2" and not outcomes and not gates) or
                    (row["level"] in {"L1", "L2"} and any(s != "PASS" for s in outcomes.values()))):
                missing.append(row["testplan"])
        if not any(row["level"] == "L2" for row in rows):
            issues.append("no L2 testplan items")
        if missing:
            issues.append("unverified testplan allocations: " + ", ".join(missing))
        return {"schema": 1, "level": "L2", "interface": bus, "rows": rows,
                "scenarios": scenarios, "issues": issues, "unmapped": sorted(set(names) - used)}, inputs

    def read_report(self) -> dict:
        """Check the saved report shape before exposing it to renderers."""
        data = EvidenceStore.read_json(self.path)
        if data.get("schema") != 1 or not isinstance(data.get("rows"), list):
            raise ValueError("invalid saved Trace report")
        l2 = self.request.level == "L2"
        if l2 and ((data.get("level"), data.get("interface")) != ("L2", self.request.interface)
                   or not isinstance(data.get("scenarios"), dict)):
            raise ValueError("invalid saved L2 Trace scope or scenarios")
        for key in ("unmapped", "issues"):
            if not isinstance(data.get(key, []), list) or any(not isinstance(value, str) for value in data.get(key, [])):
                raise ValueError(f"invalid Trace {key}")
        for row in data["rows"]:
            if (not isinstance(row, dict) or not isinstance(row.get("testplan"), str) or
                    "level" not in row or row["level"] not in (None, "L1", "L2", "L3", "L4", "L5")):
                raise ValueError("invalid Trace row")
            for key in ("cds", "tds", "requirements", "rtl_tests"):
                if not isinstance(row.get(key), list) or any(not isinstance(value, str) for value in row[key]):
                    raise ValueError(f"invalid Trace row {key}")
            for key in (("model_cases", "rtl_results") if l2 else ("model_cases",)):
                if not isinstance(row.get(key), dict) or any(not isinstance(value, str) for value in row[key].values()):
                    raise ValueError(f"invalid Trace row {key}")
            gates = qualification_gates(row.get("qualification_gates"), row["level"], row["testplan"])
            if l2 and gates and row.get("qualification_status") != "DEFERRED_TO_QUALIFICATION":
                raise ValueError("invalid deferred qualification allocation")
        return data

    def inspect(self) -> TraceResult:
        """Inspect an existing report and its current dependency closure."""
        action, level, bus = self.request.action, self.request.level, self.request.interface
        stage = "trace" if level == "L1" else f"trace_l2/{bus}"
        evidence = EvidenceStore(self.run_dir)
        entry = evidence.inspect_one(stage)
        if action not in ("summary", "show"):
            raise ValueError(f"unsupported Trace view: {action}")
        if not self.path.is_file():
            return TraceResult("NOT_RUN", self.run_dir, self.path, (), (), entry.freshness, entry.integrity,
                               level, bus, {}, ("Trace not run; use fx trace --run",))
        try:
            data = self.read_report()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            return TraceResult("READ", self.run_dir, self.path, (), (), entry.freshness, "INVALID",
                               level, bus, {}, (str(exc),))
        return self.result(data, entry, recorded=False)

    def result(self, data: dict, entry, *, recorded: bool) -> TraceResult:
        """Project a verified record and detect newly appearing dependencies."""
        level, bus = self.request.level, self.request.interface
        key = self.path.relative_to(self.run_dir).as_posix()
        snapshot = self.model_snapshot if level == "L1" else self.rtl_snapshot
        freshness, integrity = entry.freshness, entry.integrity
        if key not in entry.outputs or entry.state != "RECORDED" or key in entry.changes:
            integrity = "INVALID"
        if not recorded and freshness == "CLEAN" and integrity == "VERIFIED":
            # Missing records and newly discovered sources are not in the old
            # inventory. Compare observations without running any producer.
            current, inputs = snapshot()
            if current != data or set(inputs) != set(entry.inputs):
                freshness = "STALE"
        return TraceResult("RECORDED" if recorded else "READ", self.run_dir,
                           self.path, tuple(data["rows"]), tuple(data.get("unmapped", [])), freshness, integrity,
                           level, bus, data.get("scenarios", {}), tuple(data.get("issues", [])))


class TraceTask(InternalTask[TraceResult]):
    """Publish Trace only on an explicit run; other actions are read-only."""

    def __init__(self, request: TraceRequest):
        """Select the domain and qualification scope."""
        self.trace = Trace(request)

    def run(self) -> TraceResult:
        """Record an independent snapshot or inspect the existing one."""
        trace = self.trace
        if trace.request.action != "run":
            return trace.inspect()
        l1 = trace.request.level == "L1"
        stage = "trace" if l1 else f"trace_l2/{trace.request.interface}"
        data, inputs = trace.model_snapshot() if l1 else trace.rtl_snapshot()
        self.write(trace.path, data)
        entry = EvidenceStore(trace.run_dir).publish("record", stage, inputs,
                    {trace.path.relative_to(trace.run_dir).as_posix(): trace.path})
        return trace.result(data, entry, recorded=True)

    def write(self, path: Path, data: dict) -> None:
        """Atomically publish the trace report without touching authored files."""
        if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink():
            raise ValueError("unsafe trace destination")
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".trace-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
