"""Native EQY equivalence using the exact synthesized specialization."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from flexsoc.executors.resources import worker_count
from flexsoc.tasks.core.asic import StageResult, native
from flexsoc.tasks.core.pdk.views import Technology, executable
from flexsoc.tasks.signoff.common import AnalysisRequest, AnalysisTask
from flexsoc.templates.engine import templates


@dataclass(frozen=True)
class EqyRequest(AnalysisRequest):
    """Select a eqy action on the requested netlist context."""


@dataclass(frozen=True)
class EqyResult(StageResult):
    """Report eqy outcome, artifacts and evidence."""


def proof_qor(result: Path) -> dict:
    """Count partitions from the native inventory, including work never started."""
    listing = result / "partition.list"
    names = []
    if listing.is_file():
        for line in listing.read_text(encoding="utf-8").splitlines():
            tokens = line.split()
            if len(tokens) < 2 or Path(tokens[1]).name != tokens[1] or tokens[1] in (".", ".."):
                raise ValueError("malformed native EQY partition list")
            names.append(tokens[1])
    if len(set(names)) != len(names):
        raise ValueError("duplicate native EQY partition identities")
    states = {}
    for name in names:
        status = result / "strategies" / name / "induction/status"
        tokens = status.read_text(encoding="utf-8").split() if status.is_file() else []
        state = tokens[0] if tokens else "NOT_RECORDED"
        states[name] = state if state in {"PASS", "FAIL", "UNKNOWN", "ERROR", "TIMEOUT"} else "NOT_RECORDED"
    counts = Counter(states.values())
    total = len(names) if names else None
    return {"partitions": total, "proven_partitions": counts["PASS"] if total is not None else None,
            "failed_partitions": counts["FAIL"] if total is not None else None,
            "unproven_partitions": total - counts["PASS"] - counts["FAIL"] if total is not None else None,
            "partition_counts": dict(sorted(counts.items())), "partition_statuses": states,
            "proof_percent": 100 * counts["PASS"] / total if total else None}


def run_eqy(work: Path, top: str, stage: str, rtl_listing: Path, gold: Path,
                    gate: Path, technology: Technology, parameters: dict,
                    multiclock: bool, depth: int, *, total_timeout: int = 300,
                    partition_timeout: int = 30) -> dict:
    """Prove RTL-to-mapped or mapped-to-routed equivalence with concrete cell models."""
    config = work / "eqy.eqy"
    config.write_text(templates.render("signoff/eqy/eqy.eqy.j2", stage=stage,
        rtl_listing=rtl_listing, gold=gold, gate=gate, top=top, parameters=parameters,
        cell_models=tuple(map(str, technology.cell_models)), liberty=technology.liberty,
        multiclock=multiclock, depth=depth, partition_timeout=partition_timeout), encoding="utf-8")
    result = work / "eqy"
    start = monotonic()
    reason = ""
    status = "PASS"
    jobs = worker_count(1, variable="FLEXSOC_FORMAL_JOBS")
    try:
        native([executable("timeout"), "--kill-after=5s", f"{total_timeout}s",
                executable("eqy"), "-j", str(jobs), "-d", result, config], work, work / "eqy.log",
               phase=f"Equivalence proof (budget {total_timeout} s)")
    except RuntimeError as exc:
        reason = str(exc)
        status = "TIMEOUT" if "exited 124;" in reason or "timed out:" in reason else "FAIL"
    markers = [name for name in ("PASS", "FAIL", "UNKNOWN", "ERROR", "TIMEOUT") if (result / name).is_file()]
    metrics = proof_qor(result)
    if status == "PASS" and (markers != ["PASS"] or not metrics["partitions"]
                             or metrics["proven_partitions"] != metrics["partitions"]):
        status, reason = "FAIL", "EQY did not record a complete native proof"
    return {"status": status, "reason": reason, **metrics, "multiclock": multiclock,
            "proof_markers": markers, "runtime_s": monotonic() - start,
            "proof_timeout_s": total_timeout, "partition_timeout_s": partition_timeout,
            "proof_depth": depth, "proof_jobs": jobs,
            "scope": "RTL_TO_MAPPED" if stage == "post_syn" else "MAPPED_TO_IMPLEMENTED"}


class EqyTask(AnalysisTask[EqyResult]):
    """Own the eqy analysis without invoking another Task."""

    analysis = 'eqy'
    result_type = EqyResult
    native_tools = ('eqy', 'yosys', 'sby', 'bitwuzla', 'timeout')
    template_names = ('eqy/eqy.eqy.j2', 'eqy/cells.ys.j2', '../common/filelist.f.j2')
    source_names = ('eqy/eqy.py', '../../executors/resources.py')
    workload = False
    blocked_on_inputs = False

    def defaults(self) -> dict:
        """Return only settings consumed by this analysis."""
        return {'proof_depth': 5, 'proof_timeout': 300, 'partition_timeout': 30}

    def configuration(self) -> dict:
        """Validate the explicit eqy execution settings."""
        cfg = super().configuration()
        for key in ("proof_depth", "proof_timeout", "partition_timeout"):
            if type(cfg[key]) is not int or cfg[key] < 1:
                raise ValueError(f"{key} must be a positive integer")
        return cfg

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Produce the native analysis or correlate the recorded reports."""
        listing = work / "rtl.f"
        templates.write("common/filelist.f.j2", listing, lines=flist.inspect().native_lines)
        return run_eqy(work, self.top, self.request.stage, listing, self.root / syn["artifacts"]["netlist"],
                       artifacts["netlist"], tech, syn["parameters"], len(self.config.read()["clock_domains"]) > 1,
                       cfg["proof_depth"], total_timeout=cfg["proof_timeout"], partition_timeout=cfg["partition_timeout"])
