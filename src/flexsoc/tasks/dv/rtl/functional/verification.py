"""Read authored scenarios and sealed functional observations without a simulator."""
from __future__ import annotations
import json
import re
from pathlib import Path
from flexsoc.tasks.config.config import Configuration, Workspace, direct_target
from flexsoc.tasks.core.evidence.store import EvidenceStore, evidence_state
from flexsoc.tasks.core.evidence.sources import rtl_scenario_files
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from .contract import RTLTestsRequest, RTLTestsResult
from .scenario import scenario_sources


class RTLVerification:
    """Own the functional workspace boundary and read-only scenario inventory."""

    def __init__(self, request: RTLTestsRequest):
        """Resolve the selected run and scenario inputs."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        settings = Workspace(self.run_dir).metadata / "settings.json"
        if not settings.is_file() or settings.is_symlink():
            raise FileNotFoundError(f"run Config is missing: {settings}")
        self.config = json.loads(settings.read_text(encoding="utf-8"))
        self.top = self.config.get("name")
        if not isinstance(self.top, str) or not re.fullmatch(r"[A-Za-z_]\w*", self.top):
            raise ValueError("invalid configured IP name")
        self.root = self.run_dir / "dv/rtl/functional"
        self.scenarios = self.root / "scenarios"
        self.regmap = self.run_dir / f"design/rtl/csr/py/{self.top}_regmap.py"
        if (self.root / "scenarios.py").exists() or (self.root / "tests").exists():
            raise ValueError("obsolete vector scenario files found; use a fresh workspace")
        if any(path.is_symlink() for path in (self.root, self.scenarios, self.regmap)):
            raise ValueError("unsafe RTL test path")

    def source_files(self, required: bool = True) -> tuple[Path, ...]:
        """Discover authored Python sources without executing them."""
        if not self.scenarios.is_dir() or self.scenarios.is_symlink():
            if not required and not self.scenarios.exists():
                return ()
            raise FileNotFoundError(f"RTL scenarios package missing: {self.scenarios}")
        files = rtl_scenario_files(self.scenarios)
        if (self.scenarios / "__init__.py") not in files or sum(path.is_relative_to(self.scenarios) for path in files) < 2:
            raise ValueError("RTL scenarios must contain an __init__.py and test modules")
        if any(path.is_symlink() or not path.is_file() for path in files):
            raise ValueError("unsafe RTL scenario module")
        return files

    def names(self) -> tuple[str, ...]:
        """Return visible scenario identifiers from authored filenames."""
        self.source_files()
        return tuple(source.stem for source in scenario_sources(self.scenarios))

    def inputs(self, *sources: Path) -> dict[str, Path]:
        """Map workspace-owned input paths to Evidence keys."""
        return {source.relative_to(self.run_dir).as_posix(): source for source in sources}

    def evidence(self, stage: str) -> str:
        """Read the generic Evidence state for a stage without writing."""
        entry = EvidenceStore(self.run_dir).inspect_one(stage)
        return evidence_state(entry.freshness, entry.integrity, present=entry.state != "MISSING")

    def has_csr(self) -> bool:
        """Detect authored register maps without requiring generated collateral."""
        return bool(self.config.get("csr_banks") or tuple((self.run_dir / "design/rtl/csr").glob("*.hjson")))

    def show_interfaces(self) -> RTLTestsResult:
        """Describe configured logical payloads without importing authored scenarios."""
        Configuration(self.run_dir).check(self.config)
        interfaces = {}
        for name, binding in sorted(self.config.get("verification_interfaces", {}).items()):
            interfaces[name] = {**binding,
                                "protocol": ("pins" if "valid" not in binding else
                                             "ready_valid" if binding.get("ready") else "valid"),
                                "record_example": {key: 0 for key in binding["fields"]}}
        contract = {"config": str(Workspace(self.run_dir).metadata / "settings.json"),
                    "clock_domains": self.config.get("clock_domains", []),
                    "csr_banks": self.config.get("csr_banks", {}),
                    "interfaces": interfaces}
        return RTLTestsResult(self.top, "interfaces", "all", "cocotb", self.root, (),
                              status="READ", interface_contract=contract)

    def interfaces(self) -> tuple[str, ...]:
        """Select an explicit variant or the available system tops."""
        if self.request.interface != "all":
            return (self.request.interface,)
        if direct_target(self.config):
            return ("direct",)
        return tuple(bus for bus in RTL_INTERFACES if bus != "direct" and
                     ((self.config.get("kind") != "soc" and bus != "axi") or
                      (self.run_dir / "design/rtl/interfaces" / bus / f"{self.top}.sv").is_file()))

    def target(self, interface: str) -> Path:
        """Return the existing structural TB directory for this interface."""
        target = self.root / "interfaces" / interface / "tb/cocotb"
        if any(p.is_symlink() for p in (target, target.parent, target.parent.parent)):
            raise ValueError(f"unsafe TB directory: {target}")
        return target

    @staticmethod
    def execution_stage(interface: str, test: str) -> str:
        """Identify a functional execution independently of structural acceptance."""
        return f"dv/rtl/functional/execution/{interface}/{test}"

    @staticmethod
    def scenarios_status(scenarios: tuple[tuple[str, str, str, str], ...]) -> str:
        """Report recorded outcomes without interpreting an unrun test as PASS."""
        if not scenarios:
            return "NOT_RUN"
        states = {state for _, _, state, _ in scenarios}
        if states & {"FAIL", "CORRUPT", "TIMEOUT"}:
            return "FAIL"
        if any(source != "AUTHORED" for _, source, _, _ in scenarios):
            return "INCOMPLETE"
        return "PASS" if states == {"PASS"} else "NOT_RUN" if states == {"NOT_RUN"} else "INCOMPLETE"

    def summarize(self, top: str, functional: Path) -> RTLTestsResult:
        """Read the stored per-interface outcomes and their independent Evidence."""
        buses = self.interfaces()
        rows, matrix, states = [], [], []
        execution_evidence = {}
        for bus in buses:
            closure_current = None
            target = self.target(bus)
            required = (f"{top}_tb.sv", f"{top}_tb.py", "Makefile")
            prepared = all((target / name).is_file() for name in required)
            scenarios = []
            for name, source, state, reason in self.scenario_statuses(self.scenarios, target):
                if self.request.test is not None and name != self.request.test:
                    continue
                entry = EvidenceStore(self.run_dir).inspect_one(self.execution_stage(bus, name))
                current = evidence_state(entry.freshness, entry.integrity, present=entry.state != "MISSING")
                if current == "CLEAN":
                    if closure_current is None:
                        closure_current = Filelist(self.run_dir, bus).inspect().status == "CLEAN"
                    if not closure_current:
                        current = "STALE"
                execution_evidence[f"{bus}/{name}"] = current
                if state != "NOT_RUN" and (current in {"INVALID", "MISSING"} or set(entry.changes) & set(entry.outputs)):
                    state, reason = "CORRUPT", "unverified or altered execution artifacts"
                scenarios.append((name, source, state, reason))
                matrix.append((bus, "cocotb", name, source, state, reason))
            counts = {key: sum(row[2] == key for row in scenarios)
                      for key in ("PASS", "FAIL", "TIMEOUT", "NOT_RUN", "CORRUPT")}
            ready = sum(self.evidence(f"dv/rtl/functional/scenario/{name}") == "CLEAN"
                        for name, _, _, _ in scenarios)
            rows.append((bus, "cocotb", "PREPARED" if prepared else "MISSING", len(scenarios), ready,
                         counts["PASS"], counts["FAIL"], counts["TIMEOUT"], counts["NOT_RUN"], counts["CORRUPT"]))
            states.append(self.scenarios_status(tuple(scenarios)))
        if "FAIL" in states:
            status = "FAIL"
        elif states and all(state == "PASS" for state in states):
            status = "PASS"
        elif any(state != "NOT_RUN" for state in states):
            status = "INCOMPLETE"
        else:
            status = "NOT_RUN"
        return RTLTestsResult(top, "summary", self.request.interface, "cocotb", functional, (),
                              status=status, summary=tuple(rows), scenario_matrix=tuple(matrix),
                              execution_evidence=execution_evidence)

    @staticmethod
    def scenario_statuses(scenarios: Path, target: Path) -> tuple[tuple[str, str, str, str], ...]:
        """Inspect generated scenarios and the latest recorded result for this bus."""
        if not scenarios.is_dir() or scenarios.is_symlink():
            return ()
        result = []
        for source in scenario_sources(scenarios):
            source_state = "AUTHORED"
            state, reason = "NOT_RUN", ""
            record = target.parent.parent / "results" / source.stem / "run.json"
            if record.exists():
                if record.is_symlink() or not record.is_file():
                    state, reason = "CORRUPT", "unsafe run record"
                else:
                    try:
                        data = json.loads(record.read_text(encoding="utf-8"))
                        state = data["status"]
                        if state not in {"PASS", "FAIL", "TIMEOUT"}:
                            raise ValueError("unsupported run status")
                        reason = str(data.get("reason", ""))
                        if state == "FAIL":
                            failed = next((item for item in data.get("cases", ())
                                           if item.get("status") == "FAILED" and item.get("reason")), None)
                            if failed:
                                reason = f"{reason}; {failed['case']}: {failed['reason']}".strip("; ")
                            log = record.parent / "sim.log"
                            if log.is_file() and not log.is_symlink():
                                excerpt = RTLVerification.log_excerpt(log.read_text(
                                    encoding="utf-8", errors="replace"))
                                cause = next((line.strip() for line in reversed(excerpt)
                                              if re.search(r"%Error|\w+(?:Error|Exception|Failure):",
                                                           line, re.IGNORECASE)), "")
                                if cause and cause not in reason:
                                    reason = f"{reason}; {cause}".strip("; ")
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        state, reason = "CORRUPT", f"invalid run record: {exc}"
            result.append((source.stem, source_state, state, reason))
        return tuple(result)

    @staticmethod
    def log_excerpt(contents: str) -> tuple[str, ...]:
        """Preserve the last Python traceback and relevant tool errors, not make commands."""
        lines = [line.rstrip() for line in contents.splitlines()]
        tracebacks = [i for i, line in enumerate(lines)
                      if "Traceback (most recent call last):" in line]
        extracted: list[str] = []
        covered: set[int] = set()
        if tracebacks:
            start = tracebacks[-1]
            end = min(len(lines), start + 1000)
            for i in range(start + 1, end):
                # The Python exception line is the useful end of the traceback.
                if re.match(r"^\s*[\w.]+(?:Error|Exception|Failure|Exit):(?:\s|$)", lines[i]):
                    end = i + 1
                    break
                if re.match(r"^\s*make(?:\[\d+\])?: \*\*\*", lines[i]):
                    end = i
                    break
            block = [(i, lines[i]) for i in range(start, end) if lines[i].strip()]
            if len(block) > 45:
                removed = len(block) - 40
                block = [*block[:6], (-1, f"    ... {removed} traceback lines omitted; see sim.log ..."),
                         *block[-34:]]
            extracted.extend(line for _, line in block)
            covered.update(i for i, _ in block if i >= 0)

        pattern = re.compile(
            r"%Error|\berror:|\bfatal\b|\bexception\b|\bassertionerror\b|"
            r"\b(?:testfailure|timeout)\b|make(?:\[\d+\])?: \*\*\*|"
            r"undefined reference|\bERROR\s+cocotb|\bFAIL(?:ED)?\b.*(?:test|assert)",
            re.IGNORECASE)
        errors = [(i, line.strip()) for i, line in enumerate(lines)
                  if i not in covered and pattern.search(line)
                  and not re.search(r"verilator\s+-cc\s+--exe", line)]
        for _, line in errors[:8]:
            if line not in extracted:
                extracted.append(line)
        if not extracted:
            extracted = [line.strip() for line in lines if line.strip()
                         and not re.search(r"verilator\s+-cc\s+--exe", line)][-8:]
        return tuple(extracted)
