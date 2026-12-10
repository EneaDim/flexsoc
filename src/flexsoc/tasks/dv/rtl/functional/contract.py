"""Typed public request and result for functional RTL verification."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RTLTestsRequest:
    """Select an authored or functional operation in a workspace."""

    action: str = "summary"
    run_dir: Path | None = None
    test: str | None = None
    interface: str = "all"
    viewer: str = "surfer"
    coverage: bool = False
    seed: int = 1
    timeout_s: float = 900
    display_backend: str = "auto"
    wave_format: str = "auto"
    wave_view: str = "functional"
    wave_layout: Path | None = None
    prepare_only: bool = False
    waves: bool = True


@dataclass(frozen=True, slots=True)
class RTLTestsResult:
    """Describe authored scenarios and actual functional execution results."""

    top: str
    action: str
    interface: str
    backend: str
    root: Path
    outputs: tuple[Path, ...]
    status: str = "NOT_RUN"
    test: str | None = None
    log: Path | None = None
    report: Path | None = None
    exit_code: int | None = None
    reason: str = ""
    diagnostic: tuple[str, ...] = ()
    cases: tuple[tuple[str, str, str], ...] = ()
    wave: Path | None = None
    viewer: str | None = None
    viewer_status: str | None = None
    viewer_pid: int | None = None
    viewer_log: Path | None = None
    scenario_results: tuple[tuple[str, str, str, str], ...] = ()
    summary: tuple[tuple[str, str, str, int, int, int, int, int, int, int], ...] = ()
    scenario_matrix: tuple[tuple[str, str, str, str, str, str], ...] = ()
    evidence_state: str = "MISSING"
    inputs_applied: int | None = None
    checks_executed: int | None = None
    checks_failed: int | None = None
    transactions_completed: int | None = None

    sources: tuple[Path, ...] = ()
    tests: tuple[str, ...] = ()
    scenarios: dict[str, str] = field(default_factory=dict)
    execution_evidence: dict[str, str] = field(default_factory=dict)
    freshness: str = "UNKNOWN"
    integrity: str = "MISSING"
    interface_contract: dict | None = None
    metrics: dict = field(default_factory=dict)
    html_report: Path | None = None
    viewer_details: dict = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        """Serialize generated paths and actual simulator status."""
        return {"top": self.top, "action": self.action, "interface": self.interface,
                "backend": self.backend, "metrics": self.metrics,
                "html_report": str(self.html_report) if self.html_report else None,
                "interface_contract": self.interface_contract, "sources": [str(p) for p in self.sources],
                "tests": list(self.tests), "scenarios": self.scenarios, "root": str(self.root), "test": self.test,
                "outputs": [str(path) for path in self.outputs], "status": self.status,
                "evidence_state": self.evidence_state, "freshness": self.freshness,
                "integrity": self.integrity, "execution_evidence": self.execution_evidence,
                "inputs_applied": self.inputs_applied,
                "checks_executed": self.checks_executed,
                "checks_failed": self.checks_failed,
                "transactions_completed": self.transactions_completed,
                "log": str(self.log) if self.log else None,
                "report": str(self.report) if self.report else None,
                "exit_code": self.exit_code, "reason": self.reason,
                "diagnostic": list(self.diagnostic),
                "wave": str(self.wave) if self.wave else None,
                "viewer": self.viewer, "viewer_status": self.viewer_status,
                "viewer_details": self.viewer_details,
                "viewer_pid": self.viewer_pid,
                "viewer_log": str(self.viewer_log) if self.viewer_log else None,
                "cases": [{"case": name, "status": status, "reason": reason}
                          for name, status, reason in self.cases],
                "scenario_results": [{"scenario": name, "source": source, "status": status,
                               "reason": reason}
                              for name, source, status, reason in self.scenario_results],
                "summary": [{"interface": itf, "backend": backend, "tb": state,
                             "scenarios": total, "ready": ready, "pass": passed,
                             "fail": failed, "timeout": timeout, "not_run": not_run, "corrupt": corrupt}
                            for itf, backend, state, total, ready, passed, failed, timeout, not_run, corrupt
                            in self.summary],
                "scenario_matrix": [{"interface": bus, "backend": backend,
                                     "scenario": name, "source": source,
                                     "status": state, "reason": reason}
                                    for bus, backend, name, source, state, reason
                                    in self.scenario_matrix]}
