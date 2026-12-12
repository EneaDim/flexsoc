"""Read-only aggregation of independently recorded signoff analyses."""
from dataclasses import dataclass
import re

from flexsoc.tasks.core.asic import StageResult, ASICStage
from flexsoc.tasks.signoff.common import ANALYSES, AnalysisRequest
from flexsoc.tasks.signoff.sta.sta import timing_comparison


@dataclass(frozen=True)
class SignoffRequest(AnalysisRequest):
    """Inspect signoff evidence for one abstraction, interface and workload."""


@dataclass(frozen=True)
class SignoffResult(StageResult):
    """Report recorded analysis outcomes and optional cross-stage comparison."""


class SignoffTask(ASICStage[SignoffResult]):
    """Inspect evidence without running, constructing or validating another Task."""

    result_type = SignoffResult

    def __init__(self, request: SignoffRequest):
        """Bind the read-only signoff scope."""
        if request.stage not in ("post_syn", "post_impl") or not re.fullmatch(r"[A-Za-z_]\w*", request.test):
            raise ValueError("invalid signoff scope")
        self.base_stage = f"signoff/{request.stage}/{request.interface}"
        super().__init__(request, f"signoff/{request.stage}")

    def run(self) -> SignoffResult:
        """Reject non-inspection actions before any work is performed."""
        if self.request.action not in ("summary", "show"):
            raise ValueError("signoff is read-only; run the independent analysis commands")
        return self.inspect()

    def inspect(self, status: str | None = None) -> SignoffResult:
        """Read one independent result or aggregate the recorded outcomes without execution."""
        details = {}
        for name in ANALYSES:
            selected = f"{self.base_stage}/{name}"
            if name in ("gls", "power_analysis", "fusion"):
                selected += f"/{self.request.test}"
            result = self.inspect_stage(selected)
            details[name] = {**result.details, "status": result.status, "freshness": result.freshness,
                             "integrity": result.integrity}
        # EQY is optional only when no execution exists. A recorded failure,
        # stale proof or damaged record must remain visible and block completion.
        expected = {"sta": "PASS", "power_estimate": "GENERATED", "gls": "PASS",
                    "power_analysis": "GENERATED", "fusion": "GENERATED", "eqy": "PASS"}
        eqy = details["eqy"]
        required = list(ANALYSES)
        if eqy["status"] == "NOT_RUN" and eqy["integrity"] == "MISSING":
            required.remove("eqy")
            eqy["reason"] = "Optional; formal equivalence not established"
        states = [details[name]["status"] for name in required]
        clean = all(details[name]["freshness"] == "CLEAN" and details[name]["integrity"] == "VERIFIED"
                    for name in required)
        integrity = "CORRUPT" if any(details[name]["integrity"] == "CORRUPT" for name in required) else (
            "VERIFIED" if all(details[name]["integrity"] == "VERIFIED" for name in required) else "MISSING")
        if any(state in ("FAIL", "BLOCKED", "TIMEOUT") for state in states):
            outcome = "FAIL"
        elif all(state == "NOT_RUN" for state in states) and integrity == "MISSING":
            outcome = "NOT_RUN"
        elif clean and all(details[name]["status"] == expected[name] for name in required):
            outcome = "COMPLETE"
        else:
            outcome = "PARTIAL"
        # Compute the comparison from independent current records, not another STA run.
        comparison = {}
        if self.request.stage == "post_impl" and self.request.action == "show":
            prior = self.inspect_stage(f"signoff/post_syn/{self.request.interface}/sta")
            comparison = {"comparison": timing_comparison({**prior.details, "freshness": prior.freshness,
                "integrity": prior.integrity}, details["sta"])}
        return SignoffResult(self.request.action, self.base_stage, self.request.interface, outcome, "—", "—",
                          "CLEAN" if clean else "STALE" if any(d["freshness"] == "STALE" for d in details.values()) else "UNKNOWN",
                          integrity, {**details, **comparison})
