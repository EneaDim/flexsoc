"""Canonical RTL lint evidence for the public filelist contract.

The Task owns native tool execution, parsing, classification and Evidence.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from flexsoc.tasks.config.config import Workspace, direct_target
from flexsoc.executors.process import ExecutionContext
from flexsoc.executors.command_log import append_external
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.lint.lint import PRIORITIES, TOOLS, classify, read_policy
from flexsoc.tasks.core.evidence.store import EvidenceStore

from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
_DIAG = re.compile(r"^(.*?):(\d+)(?::(\d+)(?:-\d+)?)?:\s*(?:(error|warning|note|info)\s*:\s*)?(.*)$", re.I)


@dataclass(frozen=True, slots=True)
class LintRequest:
    """Select an independent lint operation and its workspace."""

    project_root: Path
    workspace: Path
    action: str = "summary"
    interface: str = "all"
    tool: str = "slang"
    priority: str = "all"
    owner: str = "all"


@dataclass(frozen=True, slots=True)
class LintResult:
    """Expose saved analyzer outcomes and diagnostics without running tools."""

    top: str
    action: str
    root: Path
    records: tuple[dict[str, Any], ...]
    diagnostics: tuple[dict[str, Any], ...]
    filters: dict[str, str]
    owner_matrix: tuple[dict[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """Return one structured result without altering saved evidence."""
        return {"schema": "flexsoc.lint.v2", "top": self.top, "action": self.action,
                "root": str(self.root), "filters": self.filters,
                "tools": list(self.records), "owners": list(self.owner_matrix),
                "diagnostics": list(self.diagnostics)}


class LintBackend:
    """Execute a native lint tool and normalize its observed diagnostics."""

    def __init__(self, top: str):
        """Use the selected top and shared diagnostic classification policy."""
        self.top = top
        self.policy = read_policy()

    @staticmethod
    def absolute_source(file: str, project: Path, run: Path) -> Path:
        """Resolve diagnostic-relative paths against the invocation cwd first."""
        path = Path(str(file).removeprefix("file://").removeprefix("file:"))
        if path.is_absolute():
            return path.resolve()
        project_file = (project / path).resolve()
        return project_file if project_file.exists() else (run / path).resolve()

    @staticmethod
    def ownership(file: str, project: Path, run: Path) -> str:
        """Source-based ownership; never infer ownership from a warning message."""
        return LintBackend._ownership(LintBackend.absolute_source(file, project, run), project, run)

    @staticmethod
    def _ownership(path: Path, project: Path, run: Path) -> str:
        """Classify an already resolved source identity."""
        try:
            rel = path.relative_to(project)
            if rel.parts[:2] == ("hw", "ips") and len(rel.parts) > 2 and rel.parts[2] in {"pkgs", "prim", "prim_opentitan"}:
                return "common"
        except ValueError:
            pass
        if path.is_relative_to(run / "design/rtl/dependencies/shared"):
            return "common"
        if path.is_relative_to(run):
            return "ip"
        return "common"

    @staticmethod
    def _file(value: object, project: Path, run: Path) -> str:
        """Preserve the full resolved source location for copyable diagnostics."""
        raw = str(value or "").removeprefix("file://").removeprefix("file:")
        return str(LintBackend.absolute_source(raw, project, run)) if raw else ""

    def _entry(self, tool: str, file: str, line: int, col: int, code: str,
               severity: str, message: str, project: Path, run: Path) -> dict[str, Any]:
        """Normalize a native diagnostic with the common priority and ownership policy."""
        path = self.absolute_source(file, project, run)
        raw = str(file or "").removeprefix("file://").removeprefix("file:")
        return {"tool": tool, "priority": classify(tool, code, severity, self.policy),
                "owner": self._ownership(path, project, run),
                "file": str(path) if raw else "", "line": line, "column": col,
                "code": code, "severity": severity, "message": message}

    def _slang(self, path: Path, project: Path, run: Path) -> list[dict[str, Any]]:
        """Decode the Slang JSON diagnostics without inferring missing findings."""
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("diagnostics") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError("unexpected Slang diagnostics format")
        rows = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            loc = item.get("location") or {}
            if isinstance(loc, str):
                match = _DIAG.match(loc + ": ")
                loc = {"file": match.group(1), "line": match.group(2), "column": match.group(3)} if match else {"file": loc}
            if not isinstance(loc, Mapping):
                loc = {}
            start = loc.get("start") if isinstance(loc.get("start"), Mapping) else loc
            code = str(item.get("optionName") or item.get("code") or item.get("option") or "diagnostic").removeprefix("-W")
            severity = str(item.get("severity") or "warning").lower()
            file = str(start.get("fileName") or start.get("file") or loc.get("file") or item.get("file") or "")
            rows.append(self._entry("slang", file, int(start.get("line") or item.get("line") or 0),
                                    int(start.get("column") or 0), code, severity,
                                    str(item.get("message") or "diagnostic"), project, run))
        return rows

    def _sarif(self, path: Path, project: Path, run: Path) -> list[dict[str, Any]]:
        """Decode Verilator SARIF locations and rule identifiers."""
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
            raise ValueError("unexpected Verilator SARIF format")
        rows = []
        for batch in data["runs"]:
            for item in batch.get("results", []):
                locations = item.get("locations") or []
                physical = locations[0].get("physicalLocation", {}) if locations else {}
                region = physical.get("region", {})
                file = physical.get("artifactLocation", {}).get("uri", "")
                rows.append(self._entry("verilator", file, int(region.get("startLine") or 0),
                                        int(region.get("startColumn") or 0), str(item.get("ruleId") or "diagnostic"),
                                        str(item.get("level") or "warning"),
                                        str((item.get("message") or {}).get("text") or "diagnostic"), project, run))
        return rows

    def _text(self, tool: str, raw: str, project: Path, run: Path) -> list[dict[str, Any]]:
        """Decode Verible text diagnostics using the recorded source locations."""
        rows = []
        for line in raw.splitlines():
            match = _DIAG.match(line.strip())
            if match:
                file, lineno, col, severity, message = match.groups()
                code_match = re.search(r"\[([\w-]+)\]\s*$", message)
                code = code_match.group(1) if code_match else "syntax" if tool == "verible-syntax" else "verible"
                rows.append(self._entry(tool, file, int(lineno), int(col or 0), code,
                                        severity or ("error" if tool == "verible-syntax" else "warning"),
                                        message, project, run))
        return rows

    def _execute(self, argv: tuple[str, ...], project: Path, log: Path) -> tuple[int, str]:
        """Execute a real native analyzer using the shared process observer."""
        if log.is_symlink():
            raise ValueError(f"unsafe lint log: {log}")
        try:
            completed = ExecutionContext.current().processes.run(argv, cwd=project, timeout=300, capture_output=True, text=True, check=False)
            output = (completed.stdout or "") + (completed.stderr or "")
            code = completed.returncode
            append_external(argv, code, completed.stdout or "", completed.stderr or "")
        except subprocess.TimeoutExpired as exc:
            code, output = 124, str(exc)
            append_external(argv, code, "", output)
        except OSError as exc:
            code, output = 127, str(exc)
            append_external(argv, code, "", output)
        log.write_text(output, encoding="utf-8")
        return code, output

    def _run_one(self, name: str, sources: tuple[Path, ...], filelist: Path,
                 project: Path, run: Path, directory: Path) -> dict[str, Any]:
        """Run one selected tool and retain exactly the artifacts it produces."""
        folder = directory / name
        writer = EvidenceStore(run)
        writer.checked_file(folder.relative_to(run).as_posix())
        log = folder / "tool.log"
        evidence = folder / ("diagnostics.json" if name == "slang" else "diagnostics.sarif" if name == "verilator" else "results.json")
        for target in (folder, log, evidence, folder / "summary.json"):
            if target.is_symlink():
                raise ValueError(f"unsafe lint destination: {target}")
        folder.mkdir(parents=True, exist_ok=True)
        evidence.unlink(missing_ok=True)
        logs = [log]
        rows: list[dict[str, Any]] = []
        commands: list[list[str]] = []
        codes: list[int] = []
        error = ""
        if name == "slang":
            argv = ("slang", "--single-unit", "--top", self.top,
                    "--timescale=1ns/1ps", "-DSYNTHESIS", "--error-limit=0",
                    "--diag-abs-paths", "--diag-json", str(evidence),
                    "-Weverything", "-f", str(filelist))
            commands.append(list(argv))
            rc, _ = self._execute(argv, project, log)
            codes.append(rc)
            if rc != 0:
                error = f"Slang exit code {rc}; see {log}"
            if evidence.is_file():
                try:
                    rows = self._slang(evidence, project, run)
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    error = str(exc)
            else:
                error = "Slang did not generate diagnostic JSON"
        elif name == "verilator":
            argv = ("verilator", "--lint-only", "--sv", "-DSYNTHESIS", "-Wno-fatal",
                    "-Wall", "--diagnostics-sarif-output", str(evidence),
                    "-f", str(filelist), "--top-module", self.top)
            commands.append(list(argv))
            rc, _ = self._execute(argv, project, log)
            codes.append(rc)
            if rc != 0:
                error = f"Verilator exit code {rc}; see {log}"
            if evidence.is_file():
                try:
                    rows = self._sarif(evidence, project, run)
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    error = str(exc)
            else:
                error = "Verilator did not generate SARIF"
        else:
            binary = "verible-verilog-syntax" if name == "verible-syntax" else "verible-verilog-lint"
            # Verible is file-scoped (no top elaboration or filelist parser).
            # Persist each file's raw output; aggregate without hiding parse errors.
            with log.open("w", encoding="utf-8") as transcript:
                for index, source in enumerate(sources):
                    argv = (binary, "--ruleset=all", str(source)) if name == "verible-lint" else (binary, str(source))
                    commands.append(list(argv))
                    source_log = folder / (hashlib.sha256(str(source).encode()).hexdigest()[:16] + ".log")
                    rc, output = self._execute(argv, project, source_log)
                    logs.append(source_log)
                    codes.append(rc)
                    if index:
                        transcript.write("\n")
                    transcript.write(f"$ {' '.join(argv)}\n")
                    transcript.write(output)
                    findings = self._text(name, output, project, run)
                    rows.extend(findings)
                    if rc == 127:
                        error = f"{binary} not available"
                        break
                    if rc != 0 and not error:
                        # Verible lint exits 1 for rule violations.  Findings are
                        # valid evidence, not an execution failure.  Other exit
                        # codes (or exit 1 without parsed findings) remain errors.
                        if not (name == "verible-lint" and rc == 1
                                and findings):
                            error = f"{binary} exited with code {rc}; see {log}"
            with evidence.open("w", encoding="utf-8") as stream:
                json.dump(rows, stream, indent=2)
                stream.write("\n")
        counts = Counter(d["priority"] for d in rows)
        return {"tool": name, "status": "FAILED" if error else "PASS",
                "returncode": max(codes or [127]), "reason": error,
                "counts": {p: counts[p] for p in PRIORITIES},
                "diagnostics": rows, "command": commands,
                "log": str(log.relative_to(run)), "evidence": str(evidence.relative_to(run)),
                "artifacts": [p.relative_to(run).as_posix() for p in (*logs, evidence) if p.is_file()]}


class LintRecords:
    """Inspect sealed lint outcomes and apply view filters."""

    def __init__(self, request: LintRequest):
        """Retain the selected view and scope."""
        self.request = request

    @staticmethod
    def _fresh(doc: Mapping[str, Any], run: Path, project: Path) -> bool:
        """Read-only evidence freshness check on source/filelist hashes."""
        try:
            filelist = run / str(doc["filelist"])
            if hashlib.sha256(filelist.read_bytes()).hexdigest() != doc["filelist_sha256"]:
                return False
            task = Filelist(run, doc["interface"], project_root=project)
            closure = task.inspect()
            if closure.status != "CLEAN" or task.path != filelist:
                return False
            roots = task.source_paths()
            # Lint may have run before or after relocation. The current source
            # set must match the complete recorded set, not just its basenames.
            recorded = {roots.resolve(name): sha for name, sha in doc["sources"].items()}
            current = {path: task.digest(path) for path in closure.sources}
            return recorded == current
        except (OSError, KeyError, ValueError):
            return False

    def _read_record(self, run: Path, project: Path, bus: str, tool: str, closure_status: str) -> tuple[dict, str]:
        """Inspect a tool's Evidence, or its historical sealed interface record."""
        directory = run / "dv/rtl/lint" / bus
        path = directory / tool / "summary.json"
        evidence = EvidenceStore(run)
        stage = f"dv/rtl/lint/{bus}/{tool}"
        entry = evidence.inspect_one(stage)
        if entry.state != "MISSING" or entry.integrity == "CORRUPT" or path.exists() or path.is_symlink():
            key = path.relative_to(run).as_posix()
            if entry.state != "RECORDED" or entry.integrity != "VERIFIED" or key not in entry.outputs or entry.changes.keys() & entry.outputs.keys():
                return {}, "CORRUPT"
            doc = evidence.read_json(path)
            if doc.get("schema") != "flexsoc.lint.tool.v1" or doc.get("interface") != bus or doc.get("top") != self.top or doc.get("tool", {}).get("tool") != tool:
                return {}, "CORRUPT"
            item = doc["tool"]
            required = {key, item["log"], *item["artifacts"]}
            if item["status"] == "PASS":
                required.add(item["evidence"])
            variant = run / "design/rtl/interfaces" / bus / "flist"
            expected_inputs = {p.relative_to(run).as_posix() for p in (variant / "rtl.f", variant / "rtl.f.json")}
            if set(entry.inputs) != expected_inputs or set(entry.outputs) != required:
                return {}, "CORRUPT"
            fresh = entry.freshness == "CLEAN" and closure_status == "CLEAN"
            return item, "CLEAN" if fresh else "STALE"
        path = directory / "summary.json"
        if not path.exists() and not path.is_symlink():
            return {}, "NOT_RUN"
        try:
            seal = evidence.checked_file(path.with_suffix(".sha256").relative_to(run).as_posix())
            evidence.checked_file(path.relative_to(run).as_posix())
            if seal.read_text(encoding="ascii").strip() != evidence.sha256(path):
                return {}, "CORRUPT"
            doc = evidence.read_json(path)
            if doc.get("schema") != "flexsoc.lint.interface.v1" or doc.get("top") != self.top or doc.get("interface") != bus:
                return {}, "CORRUPT"
            item = doc.get("tools", {}).get(tool)
            if not item:
                return {}, "NOT_RUN"
            # A new-format run may replace one tool's historical outputs.
            # Keep the other tools independently readable from the old seal.
            prefix = f"dv/rtl/lint/{bus}/{tool}/"
            outputs = {name: digest for name, digest in doc.get("outputs_sha256", {}).items()
                       if name.startswith(prefix)}
            required = {item["log"]}
            if item["status"] == "PASS":
                required.add(item["evidence"])
            if not required <= outputs.keys() or any(evidence.sha256(evidence.checked_file(name)) != digest
                                                      for name, digest in outputs.items()):
                return {}, "CORRUPT"
            return item, "CLEAN" if self._fresh(doc, run, project) else "STALE"
        except (OSError, ValueError, KeyError, TypeError):
            return {}, "CORRUPT"

    def selection(self):
        """Resolve the requested scope and verify each selected source closure."""
        req = self.request
        if req.action not in {"run", "validate", "summary", "show"}:
            raise ValueError("lint action must be run, validate, summary or show")
        if req.interface not in (*RTL_INTERFACES, "all"):
            raise ValueError("unsupported RTL interface")
        if req.tool not in (*TOOLS, "all") or req.owner not in {"all", "ip", "common"}:
            raise ValueError("invalid tool or ownership selector")
        priorities = PRIORITIES if req.priority == "all" else tuple(part.strip().upper() for part in req.priority.split(","))
        if not priorities or any(p not in PRIORITIES for p in priorities):
            raise ValueError("priority must be P0, P1, P2, P3, all or a comma-separated list")
        project = req.project_root.resolve()
        run = req.workspace.expanduser().resolve()
        settings = Workspace(run).metadata / "settings.json"
        if settings.is_symlink() or not settings.is_file():
            raise FileNotFoundError(f"run configuration missing: {settings}")
        config = json.loads(settings.read_text(encoding="utf-8"))
        self.top = config["name"]
        if req.interface != "all":
            selected = (req.interface,)
        elif direct_target(config):
            selected = ("direct",)
        else:
            selected = tuple(bus for bus in RTL_INTERFACES if bus != "direct" and
                             (bus != "axi" or (run / "design/rtl/interfaces/axi" / f"{self.top}.sv").is_file()))
        selected_tools = TOOLS if req.tool == "all" else (req.tool,)
        closures = []
        for bus in selected:
            filelist = Filelist(run, bus, project_root=project)
            closures.append((bus, filelist, filelist.inspect()))
        return run, project, priorities, selected_tools, closures

    def inspect(self, selection=None) -> LintResult:
        """Read recorded diagnostics; never call a producer or reclassify findings."""
        req = self.request
        run, project, priorities, selected_tools, closures = selection if selection is not None else self.selection()
        records: list[dict[str, Any]] = []
        diagnostics: list[dict[str, Any]] = []
        owners: list[dict[str, Any]] = []
        for bus, filelist, closure in closures:
            recorded_tools = 0
            for tool in selected_tools:
                item, state = self._read_record(run, project, bus, tool, closure.status)
                if state != "NOT_RUN":
                    recorded_tools += 1
                if req.action == "validate" and state != "CLEAN" and (state != "NOT_RUN" or req.tool != "all"):
                    raise ValueError(f"lint/{bus}/{tool} {state}; rerun lint explicitly")
                if not item:
                    records.append({"interface": bus, "tool": tool, "status": state,
                                    "counts": {p: 0 for p in PRIORITIES}, "total": 0, "reason": ""})
                    continue
                visible = [d for d in item.get("diagnostics", ())
                           if d["priority"] in priorities
                           and (req.owner == "all" or d["owner"] == req.owner)]
                records.append({"interface": bus, "tool": tool, "status": item["status"] if state == "CLEAN" else state,
                                "technical_status": item["status"], "freshness": state,
                                "counts": {p: sum(d["priority"] == p for d in visible) for p in PRIORITIES},
                                "total": len(visible), "reason": item.get("reason", ""),
                                "log": item.get("log", ""), "evidence": item.get("evidence", ""),
                                "derived_from": item.get("derived_from")})
                if req.action == "show":
                    diagnostics.extend(dict(d, interface=bus) for d in visible)
                for owner in ("ip", "common"):
                    if req.owner not in ("all", owner):
                        continue
                    relevant = [d for d in visible if d["owner"] == owner]
                    if relevant:
                        owners.append({"interface": bus, "tool": tool, "owner": owner,
                                       "counts": {p: sum(d["priority"] == p for d in relevant)
                                                  for p in PRIORITIES}, "total": len(relevant)})
            if req.action == "validate" and not recorded_tools:
                raise ValueError(f"lint/{bus} NOT_RUN; run lint explicitly")
        return LintResult(self.top, req.action, run, tuple(records), tuple(diagnostics),
                          {"interface": req.interface, "tool": req.tool, "priority": req.priority, "owner": req.owner},
                          tuple(owners))


class LintTask(InternalTask[LintResult]):
    """Own explicit tool execution and publication of Lint Evidence."""

    def __init__(self, request: LintRequest):
        """Select the operation without starting a native tool."""
        self.request = request

    def run(self) -> LintResult:
        """Execute the selected tools or inspect their existing results."""
        records = LintRecords(self.request)
        selection = records.selection()
        if self.request.action == "run":
            run, project, _, tools, closures = selection
            for bus, filelist, closure in closures:
                self.produce(run, project, bus, run / "dv/rtl/lint" / bus,
                             tools, filelist, closure, records.top)
        result = records.inspect(selection)
        if self.request.action == "validate" and all(row["status"] in {"PASS", "NOT_RUN"}
                                                     for row in result.records):
            store = EvidenceStore(result.root)
            stages = [f"dv/rtl/lint/{row['interface']}/{row['tool']}" for row in result.records
                      if row["status"] == "PASS"]
            # Historical aggregate results remain readable, but must be
            # produced in the current format before they can be renewed.
            for stage in stages:
                entry = store.inspect_one(stage)
                if (entry.state, entry.freshness, entry.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
                    raise ValueError(f"{stage}: rerun lint to record current tool Evidence")
            for stage in stages:
                store.revalidate_record(stage)
        return result

    def produce(self, run, project, bus, directory, selected_tools, filelist, closure, top):
        """Publish independent tool records after checking the source snapshot."""
        backend = LintBackend(top)
        if closure.status != "CLEAN" or not closure.sources:
            raise ValueError(f"{bus} RTL filelist is {closure.status}; run fx flist --run first")
        evidence = EvidenceStore(run)
        inputs = {p.relative_to(run).as_posix(): p for p in (closure.path, filelist.manifest)}
        snapshot = evidence.fingerprint(inputs)
        with filelist.native_filelist() as native:
            for name in selected_tools:
                total = len(closure.sources) if name.startswith("verible-") else 1
                context = ExecutionContext.current()
                with context.activate(), context.processes.batch(f"{name} / {bus}", total) as batch:
                    result = backend._run_one(name, closure.sources, native, project, run, directory)
                    batch.status = result["status"]
                    batch.findings = len(result["diagnostics"])
                if evidence.fingerprint(inputs) != snapshot or filelist.inspect().status != "CLEAN":
                    raise ValueError("Filelist changed during lint execution")
                summary_path = directory / name / "summary.json"
                doc = {"schema": "flexsoc.lint.tool.v1", "top": top,
                       "interface": bus, "tool": result}
                evidence.write(summary_path, (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode())
                outputs = {path: run / path for path in result["artifacts"]}
                outputs[summary_path.relative_to(run).as_posix()] = summary_path
                EvidenceStore(run).publish("record", f"dv/rtl/lint/{bus}/{name}", inputs, outputs)
