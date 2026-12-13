"""Elaborate one persisted RTL interface filelist with Slang."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import Filelist, write_artifact
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.tasks.design.rtl.graph.analysis import inspect_ast
from flexsoc.tasks.design.rtl.graph.ast import RAW_AST, COMPRESSED_AST, ast_name, compress_ast, read_ast
from flexsoc.tasks.design.rtl.graph.boundary import module_boundary
from flexsoc.tasks.config.configuration import Configuration
from flexsoc.tasks.design.rtl.graph.clock_reset import discovered_domains, reconcile_domains


@dataclass(frozen=True)
class GraphRequest:
    """Select one saved filelist and the intended graph operation."""

    action: str = "summary"
    run_dir: Path | None = None
    interface: str = "reg_iface"
    project_root: Path | None = None
    force: bool = False


@dataclass(frozen=True)
class GraphResult:
    """Describe the elaborated design and its independent Evidence."""

    action: str
    interface: str
    top: str
    status: str
    ast: Path
    index: Path
    log: Path
    freshness: str
    integrity: str
    ports: tuple[dict[str, Any], ...] = ()
    events: tuple[dict[str, Any], ...] = ()
    unresolved_events: tuple[dict[str, Any], ...] = ()
    instances: tuple[str, ...] = ()
    reason: str = ""
    boundary: dict[str, Any] | None = None
    boundary_error: str = ""
    clock_candidates: tuple[dict, ...] = ()
    clock_reset_issues: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        """Return a stable JSON view rather than duplicating the full AST."""
        return {"action": self.action, "interface": self.interface, "top": self.top,
                "status": self.status, "evidence_state": "INVALID" if self.status == "CORRUPT" else self.status,
                "freshness": self.freshness, "integrity": self.integrity,
                "ast": str(self.ast), "index": str(self.index), "log": str(self.log),
                "ports": list(self.ports), "events": list(self.events),
                "unresolved_events": list(self.unresolved_events),
                "instances": list(self.instances), "reason": self.reason,
                "boundary": self.boundary, "boundary_error": self.boundary_error,
                "clock_candidates": list(self.clock_candidates),
                "clock_reset_issues": list(self.clock_reset_issues)}


class Graph:
    """Read and verify a persisted elaboration without launching Slang."""

    def __init__(self, run_dir: Path | None, interface: str, project_root: Path | None = None):
        """Bind the graph to its exact recorded source closure."""
        if interface not in RTL_INTERFACES:
            raise ValueError("unsupported graph interface")
        self.interface = interface
        self.flist = Filelist(run_dir, interface, project_root)
        self.run_dir = self.flist.run_dir
        self.top = self.flist.top
        self.folder = self.run_dir / "design/rtl/interfaces" / interface / "graph"
        self.raw_ast = self.folder / RAW_AST
        self.compressed_ast = self.folder / COMPRESSED_AST
        self.index = self.folder / "graph.json"
        self.log = self.folder / "slang.log"
        self.stage = f"design/rtl/graph/{interface}"

    @property
    def ast(self) -> Path:
        """Return the actual stored artifact; new elaborations use gzip."""
        raw = self.raw_ast.exists() or self.raw_ast.is_symlink()
        compressed = self.compressed_ast.exists() or self.compressed_ast.is_symlink()
        if raw and compressed:
            raise ValueError("ambiguous Graph AST artifacts; regenerate explicitly with --force")
        return self.raw_ast if raw else self.compressed_ast

    def inspect(self, action: str = "summary") -> GraphResult:
        """Read the saved graph and compare its inputs without launching Slang."""
        evidence = EvidenceStore(self.run_dir).inspect_one(self.stage)
        ast = self.ast
        if any(path.is_symlink() for path in (self.index, ast, self.log)):
            raise ValueError("unsafe graph artifact")
        if not self.index.is_file() or not ast.is_file():
            return GraphResult(action, self.interface, self.top,
                               "MISSING", ast, self.index, self.log,
                               evidence.freshness, evidence.integrity)
        data = json.loads(self.index.read_text(encoding="utf-8"))
        closure = self.flist.inspect()
        if ast_name(data) != ast.name or data.get("top") != self.top or data.get("interface") != self.interface:
            raise ValueError("graph index does not describe the selected interface")
        inputs = data["inputs"]
        expected = self.recorded_inputs()
        required = {path.relative_to(self.run_dir).as_posix() for path in (ast, self.index, self.log)}
        ast_digest = (evidence.outputs.get(ast.relative_to(self.run_dir).as_posix())
                      if evidence.state == "RECORDED" else self.flist.digest(ast))
        damaged = (ast_digest != data["ast_sha256"] or
                   bool(evidence.changes.keys() & evidence.outputs.keys()) or
                   (evidence.state == "RECORDED" and not required <= evidence.outputs.keys()))
        stale = inputs != expected or closure.status != "CLEAN" or evidence.freshness != "CLEAN"
        status = ("CORRUPT" if damaged or evidence.integrity == "CORRUPT" else
                  "STALE" if stale else
                  "CLEAN" if evidence.state == "RECORDED" and evidence.integrity == "VERIFIED" else "MISSING")
        return GraphResult(action, self.interface, self.top, status,
                           ast, self.index, self.log, evidence.freshness, evidence.integrity,
                           tuple(data.get("ports", ())), tuple(data.get("events", ())),
                           tuple(data.get("unresolved_events", ())),
                           tuple(data.get("instances", ())),
                           "source/filelist/AST changed" if stale else "",
                           data.get("boundary"), data.get("boundary_error", ""))

    def recorded_inputs(self) -> dict:
        """Use recorded source identities; Filelist inspection verifies their live bytes."""
        if not self.flist.manifest.is_file():
            return {}
        manifest = json.loads(self.flist.manifest.read_text(encoding="utf-8"))
        return {"filelist": self.flist.digest(self.flist.path),
                "manifest": self.flist.digest(self.flist.manifest),
                "sources": manifest["sources"], "includes": manifest["includes"]}


class GraphTask(InternalTask[GraphResult]):
    """Own explicit Slang elaboration and publication of the Graph."""

    def __init__(self, request: GraphRequest):
        """Bind the operation to the selected RTL graph."""
        self.request = request
        self.graph = Graph(request.run_dir, request.interface, request.project_root)

    def run(self) -> GraphResult:
        """Elaborate explicitly, validate the snapshot, or inspect stored files."""
        action = self.request.action
        graph = self.graph
        if action == "run":
            self.elaborate()
        elif action not in ("summary", "show", "validate"):
            raise ValueError(f"unknown graph action: {action}")
        result = graph.inspect(action)
        if action == "validate":
            if result.status == "CLEAN":
                EvidenceStore(graph.run_dir).revalidate_record(graph.stage)
            elif result.status == "STALE" or (result.status == "MISSING" and not any(
                    path.exists() or path.is_symlink() for path in (graph.raw_ast, graph.compressed_ast, graph.index, graph.log))):
                # An AST is generated evidence, never an editable source of truth.
                self.elaborate(replace_existing=True)
            else:
                raise ValueError(f"graph is {result.status}; regenerate with fx graph --run --force")
            result = graph.inspect(action)
            if result.status != "CLEAN":
                raise ValueError(f"graph validation did not produce current Evidence: {result.status}")
        if result.status == "CLEAN" and result.integrity == "VERIFIED":
            config = Configuration(graph.run_dir).read()
            result = replace(result, clock_candidates=discovered_domains(result.ports, result.events),
                             clock_reset_issues=tuple(map(str, reconcile_domains(
                                 config.get("clock_domains", []), result.ports, result.events))))
        return result

    def elaborate(self, *, replace_existing: bool = False) -> None:
        """Elaborate one current Filelist and publish its AST and symbolic boundary."""
        graph = self.graph
        flist = graph.flist.inspect()
        if flist.status != "CLEAN":
            raise ValueError(f"{self.request.interface} filelist is {flist.status}; run fx flist --run")
        if any(path.exists() for path in (graph.index, graph.raw_ast, graph.compressed_ast)) and not (self.request.force or replace_existing):
            raise FileExistsError(f"graph exists; use --force: {graph.index}")
        for target in (graph.folder, graph.raw_ast, graph.compressed_ast, graph.index, graph.log):
            if target.is_symlink() or (target != graph.folder and target.exists() and not target.is_file()):
                raise ValueError(f"unsafe graph destination: {target}")
        graph.folder.mkdir(parents=True, exist_ok=True)
        inputs = graph.recorded_inputs()
        with tempfile.TemporaryDirectory(prefix=".graph-", dir=graph.folder) as temp, \
                graph.flist.native_filelist() as native:
            candidate = Path(temp) / RAW_AST
            cst_path = Path(temp) / "cst.json"
            command = ["slang", "--single-unit", "--top", graph.top,
                       "--timescale=1ns/1ps", "-DSYNTHESIS", "--error-limit=0",
                       "--disable-instance-caching", "--ast-json", str(candidate),
                       "--ast-json-source-info", "--cst-json", str(cst_path), "-f", str(native)]
            try:
                completed = ExecutionContext.current().processes.run(command, cwd=graph.flist.project, timeout=300,
                                           capture_output=True, text=True, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError(f"Slang graph unavailable: {exc}") from exc
            if completed.returncode or not candidate.is_file() or not cst_path.is_file():
                raise RuntimeError(f"Slang elaboration failed ({completed.returncode}): "
                                   f"{(completed.stderr or completed.stdout)[-1400:]}")
            ast_data = read_ast(candidate)
            boundary = inspect_ast(ast_data, graph.top)
            root = next(node for node in ast_data["design"]["members"]
                        if node.get("kind") == "Instance" and node.get("name") == graph.top)
            native_ports = [{key: member[key] for key in ("name", "direction", "type")}
                            for member in root["body"]["members"] if member.get("kind") == "Port"]
            del root, ast_data
            # CST is transient; do not retain another full RTL representation.
            cst = json.loads(cst_path.read_text(encoding="utf-8"))
            try:
                syntax = module_boundary(cst, graph.top, native_ports)
                typed_ports = syntax.pop("ports")
                for port in boundary["ports"]:
                    port.update({key: typed_ports[port["name"]][key]
                                 for key in ("datatype", "dimensions", "resolved_type")})
                boundary["boundary"] = syntax
            except ValueError as exc:
                # Structural analysis is still valid for a boundary that
                # cannot be automatically re-declared by a wrapper.
                boundary["boundary_error"] = str(exc)
            del cst
            compressed = Path(temp) / COMPRESSED_AST
            compress_ast(candidate, compressed)
            if graph.flist.inspect().status != "CLEAN" or graph.recorded_inputs() != inputs:
                raise ValueError("Filelist changed during elaboration; rerun explicitly")
            document = {"schema": 2, "top": graph.top, "interface": self.request.interface,
                        "inputs": inputs, "ast_file": COMPRESSED_AST,
                        "ast_sha256": EvidenceStore.sha256(compressed), **boundary}
            # Replace only during explicit generation (or stale validation).
            # Historical raw artifacts remain untouched by read-only actions.
            os.replace(compressed, graph.compressed_ast)
            graph.raw_ast.unlink(missing_ok=True)
            write_artifact(graph.index, json.dumps(document, indent=2, sort_keys=True) + "\n")
            write_artifact(graph.log, f"$ {' '.join(command)}\n{completed.stdout}\n{completed.stderr}\n")
        recorded = {str(path.relative_to(graph.run_dir)): path
                    for path in (flist.path, graph.flist.manifest)}
        EvidenceStore(graph.run_dir).publish("record", graph.stage, recorded, {str(path.relative_to(graph.run_dir)): path for path in (graph.ast, graph.index, graph.log)})
