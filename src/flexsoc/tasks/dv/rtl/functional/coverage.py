"""Merge real instrumented RTL test databases and record measured coverage."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from flexsoc.executors.process import ExecutionContext, file_bytes
from flexsoc.executors.command_log import append_external
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.config import Configuration
from flexsoc.tasks.core.evidence.store import EvidenceStore
from .verification import RTLVerification
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.tasks.core.evidence.sources import rtl_tb_files


@dataclass(frozen=True, slots=True)
class CoverageRequest:
    """Select an interface and an explicit coverage operation."""

    project_root: Path
    workspace: Path
    action: str = "summary"
    interface: str = "reg_iface"
    test: str | None = None
    scope: str = "dut"
    kind: str | None = None
    uncovered_only: bool = False


@dataclass(frozen=True, slots=True)
class CoverageResult:
    """Expose technical result, freshness and integrity independently."""

    status: str
    root: Path
    summary: dict[str, object]


class Coverage:
    """Own recorded coverage databases, points and aggregate observations."""

    def __init__(self, request: CoverageRequest):
        """Resolve the workspace and the coverage output directory."""
        self.request = request
        config = Configuration(request.workspace)
        self.run_dir = config.run_dir
        self.functional = self.run_dir / "dv/rtl/functional"
        self.root = self.functional / "coverage" / request.interface
        self.stage = f"dv/rtl/coverage/{request.interface}"
        self.report = self.root / "summary.json"
        self.evidence = EvidenceStore(self.run_dir)

    @staticmethod
    def _points(root: Path) -> list[dict[str, object]]:
        """Read Verilator annotated point markers, retaining type and source."""
        points = []
        pattern = re.compile(r"^([ %~+-])(\d+)\s+(.*)$")
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            line = 0
            source = path.relative_to(root).as_posix()
            with path.open(encoding="utf-8", errors="replace") as stream:
                for raw in stream:
                    match = pattern.match(raw.rstrip("\r\n"))
                    if not match:
                        continue
                    marker, hits, body = match.groups()
                    if marker in {" ", "%", "~"}:
                        line += 1
                    elif marker in {"+", "-"} and line and body.startswith("point:"):
                        kind = re.search(r"(?:^|\s)type=(\S+)", body)
                        points.append({"file": source, "line": line,
                                       "type": kind.group(1) if kind else "point", "hits": int(hits)})
        return points

    @staticmethod
    def _scope(point: dict[str, object], dut_files: set[str], tb_files: set[str]) -> str:
        """Classify uniquely resolved DUT or authored TB paths; expose ambiguity as other."""
        source = Path(str(point["file"]))
        # Verilator may annotate by basename or retain path components.
        # Never silently attribute a basename shared by several sources.
        matches = [path for path in dut_files | tb_files if Path(path).name == source.name]
        exact = [path for path in matches if Path(path) == source or
                 (len(source.parts) > 1 and Path(path).parts[-len(source.parts):] == source.parts)]
        if len(exact) == 1:
            return "dut" if exact[0] in dut_files else "tb"
        if len(matches) == 1 and len(source.parts) == 1:
            return "dut" if matches[0] in dut_files else "tb"
        return "other"

    @staticmethod
    def _scopes(names: set[str], dut_files: set[str], tb_files: set[str]) -> dict[str, str]:
        """Index basename candidates once; retain exact/ambiguous path rules."""
        dut_by_name, tb_by_name = defaultdict(set), defaultdict(set)
        for path in dut_files:
            dut_by_name[Path(path).name].add(path)
        for path in tb_files:
            tb_by_name[Path(path).name].add(path)
        result = {}
        for name in names:
            basename = Path(name).name
            result[name] = Coverage._scope({"file": name}, dut_by_name[basename], tb_by_name[basename])
        return result

    @staticmethod
    def _counts(points: list[dict[str, object]]) -> dict[str, object]:
        """Compute hit counts with no fabricated percentages for empty types."""
        hit = sum(int(p["hits"]) > 0 for p in points)
        return {"hit": hit, "total": len(points),
                "percent": round(100 * hit / len(points), 2) if points else None}

    def databases(self) -> tuple[list[Path], list[str], dict[str, Path]]:
        """Select PASS databases sealed together with the corresponding simulation."""
        results = self.functional / "interfaces" / self.request.interface / "results"
        databases, skipped, tracked = [], [], {}
        if results.is_symlink():
            raise ValueError("unsafe RTL results directory")
        for candidate in sorted(results.glob("*/coverage.dat")):
            name = candidate.parent.name
            if not re.fullmatch(r"[A-Za-z_]\w*", name) or candidate.parent.is_symlink() or candidate.is_symlink():
                raise ValueError(f"unsafe coverage input: {candidate}")
            entry = self.evidence.inspect_one(RTLVerification.execution_stage(self.request.interface, name))
            record = candidate.parent / "run.json"
            rel = candidate.relative_to(self.run_dir).as_posix()
            record_rel = record.relative_to(self.run_dir).as_posix()
            if (entry.state != "RECORDED" or entry.integrity != "VERIFIED"
                    or entry.freshness != "CLEAN" or rel not in entry.outputs
                    or record_rel not in entry.outputs or not candidate.stat().st_size):
                skipped.append(name)
                continue
            prior = json.loads(record.read_text(encoding="utf-8"))
            if (prior.get("coverage") is not True or prior.get("status") != "PASS"
                    or prior.get("interface") != self.request.interface or prior.get("test") != name):
                skipped.append(name)
                continue
            databases.append(candidate)
            # Include the exact sealed execution and its workspace inputs, not a
            # second manually maintained copy of source fingerprints.
            for key in (*entry.inputs, *entry.outputs):
                tracked[key] = self.run_dir / key
            for path in (entry.record, entry.record.with_suffix(".sha256")):
                tracked[path.relative_to(self.run_dir).as_posix()] = path
        return databases, skipped, tracked

    def summary(self) -> CoverageResult:
        """Read recorded coverage and assess input/output hashes without writes."""
        if self.report.is_symlink() or not self.report.is_file():
            raise FileNotFoundError(f"coverage summary missing; run fx coverage --run: {self.report}")
        entry = self.evidence.inspect_one(self.stage)
        if entry.state != "RECORDED" or entry.integrity != "VERIFIED":
            raise ValueError("coverage Evidence missing or corrupt; run fx coverage --run")
        if self.report.relative_to(self.run_dir).as_posix() not in entry.outputs:
            raise ValueError("coverage summary is not recorded in Evidence")
        data = json.loads(self.report.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("status") not in {"PASS", "FAIL", "TIMEOUT"}
                or not isinstance(data.get("scenarios"), list) or not isinstance(data.get("points"), list)
                or not isinstance(data.get("total"), dict) or not isinstance(data.get("types"), dict)):
            raise ValueError("corrupt coverage summary")
        if "uncovered" not in data:
            data["uncovered"] = [p for p in data["points"] if p["scope"] == "dut" and not p["hits"]]
        current, _, _ = self.databases()
        closure = Filelist(self.run_dir, self.request.interface, project_root=self.request.project_root).inspect()
        changed = set(entry.changes)
        damaged = changed.intersection(entry.outputs)
        fresh = (closure.status == "CLEAN" and entry.freshness == "CLEAN"
                 and data["scenarios"] == [p.parent.name for p in current])
        data.update(result=data["status"], freshness="CLEAN" if fresh else "STALE",
                    integrity="CORRUPT" if damaged else "VERIFIED", changed=sorted(changed))
        status = "CORRUPT" if damaged else "STALE" if not fresh else (
            "VERIFIED" if data["status"] == "PASS" else data["status"])
        return CoverageResult(status, self.root, data)


class CoverageTask(InternalTask[CoverageResult]):
    """Merge real databases and publish the independently measured result."""

    def __init__(self, request: CoverageRequest):
        """Bind the coverage domain without running tools."""
        self.coverage = Coverage(request)

    def run(self) -> CoverageResult:
        """Dispatch the explicit analysis or a read-only report operation."""
        req = self.coverage.request
        if req.action not in {"run", "summary", "show", "validate"}:
            raise ValueError(f"unsupported coverage action: {req.action}")
        if req.interface not in RTL_INTERFACES:
            raise ValueError(f"unsupported RTL interface: {req.interface}")
        if req.test is not None:
            raise ValueError("coverage does not run tests; use fx rtest --run --coverage --test NAME")
        if req.scope not in {"dut", "tb", "other", "all"}:
            raise ValueError("unsupported coverage scope")
        if req.action == "run":
            return self.measure()
        result = self.coverage.summary()
        if req.action == "validate" and result.status == "VERIFIED":
            self.coverage.evidence.revalidate_record(self.coverage.stage)
        return result

    def measure(self) -> CoverageResult:
        """Merge and annotate real Verilator databases, then seal the report and log."""
        started = time.monotonic()
        databases, skipped, inputs = self.coverage.databases()
        if not databases:
            raise RuntimeError("no current coverage databases; run fx rtest --run --coverage first")
        filelist = Filelist(self.coverage.run_dir, self.coverage.request.interface, project_root=self.coverage.request.project_root)
        closure = filelist.inspect()
        if closure.status != "CLEAN":
            raise ValueError("coverage requires a current RTL filelist")
        dut_files = {path.as_posix() for path in (*closure.sources, *closure.includes)}
        tb_files = {path.as_posix() for path in rtl_tb_files(self.coverage.functional / "interfaces" /
                    self.coverage.request.interface / "tb/cocotb") if path.suffix in {".sv", ".svh", ".v", ".vh"}}
        before = self.coverage.evidence.fingerprint(inputs)
        merged, annotated, log = (self.coverage.root / name for name in ("merged.dat", "annotated", "coverage.log"))
        if any(path.is_symlink() for path in (self.coverage.root, self.coverage.root.parent, merged, annotated, log, self.coverage.report)):
            raise ValueError("unsafe coverage output path")
        self.coverage.root.mkdir(parents=True, exist_ok=True)
        if annotated.exists():
            shutil.rmtree(annotated)
        annotated.mkdir()
        merged.unlink(missing_ok=True)
        commands = (("verilator_coverage", "--write", str(merged), *(str(p) for p in databases)),
                    ("verilator_coverage", "--annotate", str(annotated), "--annotate-all",
                     "--annotate-points", "--annotate-min", "1", str(merged)))
        status, reason, points, captured = "PASS", "", [], []
        for argv in commands:
            try:
                done = ExecutionContext.current().processes.run(argv, cwd=self.coverage.run_dir, timeout=120, capture_output=True, text=True)
                append_external(argv, done.returncode, done.stdout, done.stderr)
                captured.append(f"$ {' '.join(argv)}\n{done.stdout}\n{done.stderr}\nexit={done.returncode}")
                if done.returncode:
                    status, reason = "FAIL", f"verilator_coverage exited with code {done.returncode}"
                    break
            except (OSError, subprocess.TimeoutExpired) as exc:
                status = "TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else "FAIL"
                reason = str(exc)
                captured.append(reason)
                append_external(argv, -1, "", reason)
                break
        log.write_text("\n".join(captured) + "\n", encoding="utf-8")
        if status == "PASS":
            if merged.is_file() and merged.stat().st_size:
                points = self.coverage._points(annotated)
            if not points:
                status, reason = "FAIL", "Verilator produced no measured coverage points"
        if filelist.inspect().status != "CLEAN" or self.coverage.evidence.fingerprint(inputs) != before:
            raise RuntimeError("coverage inputs changed during measurement; report not accepted")
        scopes = self.coverage._scopes({p["file"] for p in points}, dut_files, tb_files)
        classified = [{**p, "scope": scopes[p["file"]]} for p in points]
        scoped = [p for p in classified if p["scope"] == "dut"]
        if status == "PASS" and not scoped:
            status, reason = "FAIL", "Verilator produced no DUT coverage points"
        by_type, by_file = {}, {}
        for point in scoped:
            by_type.setdefault(point["type"], []).append(point)
            by_file.setdefault(point["file"], []).append(point)
        data = {
            "schema_version": 3, "status": status, "reason": reason, "interface": self.coverage.request.interface,
            "scenarios": [p.parent.name for p in databases], "skipped_stale_scenarios": skipped,
            "total": self.coverage._counts(scoped),
            "types": {kind: self.coverage._counts(group) for kind, group in sorted(by_type.items())},
            "files": {name: self.coverage._counts(group) for name, group in sorted(by_file.items())},
            "tb_total": self.coverage._counts([p for p in classified if p["scope"] == "tb"]),
            "other_total": self.coverage._counts([p for p in classified if p["scope"] == "other"]),
            "points": classified,
            "scope_note": "Unresolved or ambiguous source identities are reported as other, not DUT.",
            "commands": [list(argv) for argv in commands], "log": str(log),
            "metrics": {"execution_seconds": time.monotonic() - started,
                        "results_bytes": file_bytes([merged, log, *annotated.rglob("*")]),
                        "database_bytes": file_bytes(databases)},
        }
        with self.coverage.report.open("w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
        artifacts = [self.coverage.report, log, merged, *annotated.rglob("*")]
        outputs = {p.relative_to(self.coverage.run_dir).as_posix(): p for p in artifacts if p.is_file()}
        EvidenceStore(self.coverage.run_dir).publish("record", self.coverage.stage, inputs, outputs)
        return self.coverage.summary()
