"""Shared ASIC artifact and provenance operations, using the existing Evidence store."""
from __future__ import annotations

import json
import math
import re
import subprocess
import shutil
from dataclasses import dataclass, field
from typing import Generic, TypeVar
from pathlib import Path

from flexsoc.tasks.config.config import Configuration, direct_target, repository_root

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES, ASIC_INTERFACES, rtl_top_path
from flexsoc.tasks.design.rtl.sdc.sdc import Sdc, SdcRequest
from flexsoc.tasks.core.pdk.views import absolute_path, accepted_technology, executable


@dataclass(frozen=True)
class StageRequest:
    """Common workspace and lifecycle selectors for ASIC producers."""

    action: str = "summary"
    run_dir: Path | None = None
    interface: str = "reg_iface"
    project_root: Path | None = None
    new_attempt: bool = False
    reuse: bool = False


@dataclass(frozen=True)
class StageResult:
    """Report technical outcome separately from acceptance and result freshness."""

    action: str
    stage: str
    interface: str
    status: str
    settings: str
    authored: str
    freshness: str
    integrity: str
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        """Serialize the public result without performing engineering work."""
        return vars(self).copy()


def write_json(path: Path, data: dict) -> None:
    """Write a stage-owned JSON artifact atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    EvidenceStore(path.parent).write(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode())


def number(value: object, label: str, minimum: float = 0, maximum: float = math.inf) -> float:
    """Validate a finite engineering parameter before emitting a native script."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"invalid {label}: {value!r}")
    return float(value)


def external_hashes(paths) -> dict[str, str]:
    """Fingerprint external technology, source and executable bytes with shared SHA-256."""
    return {str(path): EvidenceStore.sha256(path.resolve(strict=True)) for path in sorted(set(paths))}


def current_external(values: dict) -> bool:
    """Check previously recorded external inputs without invoking a tool."""
    try:
        return external_hashes(Path(name) for name in values) == values
    except (OSError, ValueError):
        return False


def native(argv, cwd: Path, log: Path, *, env=None, timeout: int = 14400, phase: str | None = None) -> str:
    """Execute a real EDA command, retaining diagnostics even on failure."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as stream:
        try:
            result = ExecutionContext.current().processes.run(tuple(map(str, argv)), cwd=cwd,
                stdout=stream, stderr=subprocess.STDOUT, env=env, timeout=timeout, check=False, phase=phase)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"native command timed out: {log}") from exc
    if result.returncode:
        raise RuntimeError(f"{argv[0]} exited {result.returncode}; see {log}")
    return log.read_text(encoding="utf-8", errors="replace")


def require_files(*paths: Path) -> None:
    """Require nonempty real native outputs, not just a successful process exit."""
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"missing or empty native artifact: {path}")


ResultT = TypeVar("ResultT", bound=StageResult)


class ASICReader(Generic[ResultT]):
    """Read current ASIC Evidence and its inputs without a producer lifecycle."""

    result_type: type[ResultT] = StageResult

    def __init__(self, request: StageRequest, stage: str):
        """Bind existing workspace paths and the shared evidence inventory."""
        if request.interface not in (ASIC_INTERFACES if stage in ("syn", "signoff/post_syn") else IP_INTERFACES):
            raise ValueError("select one IP interface for the ASIC flow")
        self.request = request
        self.config = Configuration(request.run_dir)
        self.root = self.config.run_dir
        absolute_path(str(self.root))
        config = self.config.read()
        self.top = config["name"]
        if request.interface == "direct" or direct_target(config):
            rtl_top_path(self.root, config, request.interface)
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.top):
            raise ValueError("ASIC top must be a simple Verilog identifier")
        self.store = EvidenceStore(self.root)
        self.stage = f"{stage}/{request.interface}"
        self.folder = self.root / self.stage
        self.settings = self.store.checked_file(f"{self.stage}/settings.json")
        self.project = repository_root(request.project_root)
        absolute_path(str(self.project))

    def inventory(self, *paths: Path) -> dict[str, Path]:
        """Return checked workspace-relative keys for the existing Evidence store."""
        return {path.relative_to(self.root).as_posix(): self.store.checked_file(path.relative_to(self.root).as_posix()) for path in paths}

    def evidence_inputs(self, stage: str, expected: str) -> dict[str, Path]:
        """Consume only current upstream acceptance or recorded execution evidence."""
        entry = self.store.inspect_one(stage)
        if (entry.state, entry.freshness, entry.integrity) != (expected, "CLEAN", "VERIFIED"):
            raise ValueError(f"{stage}: expected {expected}/CLEAN/VERIFIED, got {entry.state}/{entry.freshness}/{entry.integrity}")
        return self.inventory(entry.record, entry.record.with_suffix(".sha256"),
                              *(self.root / name for name in (*entry.inputs, *entry.outputs)))

    def rtl_inputs(self) -> tuple[Filelist, Path, dict[str, Path], tuple[Path, ...]]:
        """Consume the accepted timing constraints and sealed Slang source closure."""
        flist = Filelist(self.root, self.request.interface, self.project)
        closure = flist.inspect()
        if closure.status != "CLEAN":
            raise ValueError("RTL filelist is not current; run fx flist --run")
        sdc = Sdc(SdcRequest(run_dir=self.root, interface=self.request.interface, project_root=self.project))
        files = self.evidence_inputs(flist.stage, "RECORDED")
        files.update(self.evidence_inputs(sdc.authored_stage, "ACCEPTED"))
        files.update(self.inventory(self.config.path, sdc.constraints))
        external = []
        for line in closure.native_lines:
            absolute_path(line.removeprefix("+incdir+"))
        for path in (*closure.sources, *closure.includes):
            absolute_path(str(path))
            if path.is_relative_to(self.root):
                files.update(self.inventory(path))
            else:
                external.append(path)
        return flist, sdc.constraints, files, tuple(external)

    def inspect_stage(self, stage: str, status: str | None = None) -> ResultT:
        """Read an explicitly selected stage without constructing another Task."""
        authored = self.store.inspect_one(stage)
        entry = self.store.inspect_one(f"{stage}/execution")
        data = self.read_execution(entry)
        freshness = entry.freshness
        if data and (not current_external(data.get("external", {})) or not self.current_rtl() or not self.current_technology(data.get("external", {}))):
            freshness = "STALE"
        return self.result_type(self.request.action, stage, self.request.interface,
                          status or data.get("status", "NOT_RUN"), str(self.store.checked_file(f"{stage}/settings.json")),
                          authored.freshness, freshness, entry.integrity, data)

    def current_rtl(self) -> bool:
        """Detect changed source closure, including a newly added authored RTL file."""
        try:
            return Filelist(self.root, self.request.interface, self.project).inspect().status == "CLEAN"
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def current_technology(self, external: dict | None = None) -> bool:
        """Check accepted external technology views without modifying the workspace."""
        try:
            technology = accepted_technology(self.store)
            if external is not None and not {str(path) for path in technology.files()} <= external.keys():
                return False
        except (OSError, ValueError):
            return False
        return True

    def read_execution(self, entry) -> dict:
        """Read only a recorded and untampered result, never discover old output files."""
        report = f"{entry.stage}/summary.json"
        if entry.integrity == "VERIFIED" and report in entry.outputs and report not in entry.changes:
            return self.store.read_json(self.root / report)
        return {}

    def require_stage(self, stage: str, status: str = "GENERATED") -> tuple[dict, dict[str, Path]]:
        """Require a successful current upstream artifact set and external fingerprints."""
        entry = self.store.inspect_one(f"{stage}/execution")
        data = self.read_execution(entry)
        if (data.get("status") != status or not current_external(data.get("external", {}))
                or not self.current_technology(data.get("external", {}))
                or not {"pdk/settings.json", "pdk/views.json"} <= entry.inputs.keys()):
            raise ValueError(f"{stage}: missing, failed or stale technical result")
        return data, self.evidence_inputs(entry.stage, "RECORDED")


class ASICStage(ASICReader[ResultT], InternalTask[ResultT]):
    """Shared ASIC lifecycle; concrete Tasks own native producers."""

    def defaults(self) -> dict:
        """Return stage-specific editable settings supplied by the concrete task."""
        raise NotImplementedError

    def configuration(self) -> dict:
        """Read and validate the concrete stage's configuration."""
        raise NotImplementedError

    def setup(self) -> ResultT:
        """Create only a missing settings scaffold; preserve authored edits."""
        created = not self.settings.exists()
        if created:
            write_json(self.settings, self.defaults())
        return self.inspect("CREATED" if created else "PRESERVED")

    def validate(self) -> ResultT:
        """Accept only the stage's explicitly validated authored settings."""
        inputs = self.inventory(self.settings)
        before = self.store.fingerprint(inputs)
        self.configuration()
        if self.store.fingerprint(inputs) != before:
            raise ValueError("ASIC settings changed during validation")
        self.store.publish("accept", self.stage, inputs)
        return self.inspect("ACCEPTED")

    def run(self) -> ResultT:
        """Dispatch one public action with no implicit upstream producer calls."""
        if self.request.action == "setup":
            return self.setup()
        if self.request.action == "validate":
            return self.validate()
        if self.request.action == "run":
            self.evidence_inputs(self.stage, "ACCEPTED")
            return self.produce()
        if self.request.action in {"summary", "show"}:
            return self.inspect()
        raise ValueError(f"unsupported ASIC action: {self.request.action}")

    def inspect(self, status: str | None = None) -> ResultT:
        """Read the most recent stage record, checking external provenance too."""
        return self.inspect_stage(self.stage, status)

    def attempt(self, inputs: dict[str, Path], external: dict[str, str], *, resume=False) -> Path:
        """Use a numeric attempt; resume only sealed compatible physical checkpoints."""
        directory = self.store.checked_file(f"{self.stage}/attempts")
        directory.mkdir(parents=True, exist_ok=True)
        numbers = [int(p.name) for p in directory.iterdir() if re.fullmatch(r"[0-9]{4,}", p.name)]
        latest = max(numbers, default=0)
        number = latest + 1 if self.request.new_attempt or not latest else latest
        path = self.store.checked_file(f"{self.stage}/attempts/{number:04d}")
        if path.exists():
            if not path.is_dir():
                raise ValueError(f"unsafe native attempt path: {path}")
            entry = self.store.inspect_one(f"{self.stage}/execution")
            data = self.read_execution(entry)
            if (resume and entry.integrity == "VERIFIED" and data.get("attempt") == str(path.relative_to(self.root))
                    and entry.inputs == self.store.fingerprint(inputs) and data.get("external") == external):
                return path
            # Explicit execution replaces only this stage-owned numeric attempt.
            # Never remove historic hash-named directories or another stage's files.
            shutil.rmtree(path)
        path.mkdir()
        return path

    def record(self, inputs: dict[str, Path], before: dict, external: dict, data: dict,
               outputs: tuple[Path, ...], *, analysis: str | None = None) -> None:
        """Record measured outputs only if their consumed input bytes remained unchanged."""
        if self.store.fingerprint(inputs) != before or not current_external(external) or not self.current_rtl() or not self.current_technology(external):
            raise ValueError("ASIC inputs changed during native execution")
        key = f"{self.stage}/execution" + (f"/{analysis}" if analysis else "")
        report = self.store.checked_file(f"{key}/summary.json")
        data = {**data, "external": external}
        write_json(report, data)
        self.store.publish("record", key, inputs, self.inventory(report, *outputs))

    def tools(self, *names: str) -> tuple[Path, ...]:
        """Locate the explicitly required native executables."""
        return tuple(executable(name) for name in names)

    def produce(self) -> ResultT:
        """Run the technical producer implemented by the concrete stage."""
        raise NotImplementedError
