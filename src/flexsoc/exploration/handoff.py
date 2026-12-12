"""Read and validate a recorded candidate for explicit continuation in its own workspace."""
from pathlib import Path

from flexsoc.api.syn import SynAPI, SynRequest
from flexsoc.api.signoff.sta import StaAPI, StaRequest
from flexsoc.api.signoff.power_estimate import PowerEstimateAPI, PowerEstimateRequest
from flexsoc.exploration.report import current, summarize_trial
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES
from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES


def select_candidate(output: Path, profile: str, project: Path) -> Path:
    """Return the original trial directory only for unchanged, current feasible results."""
    store = EvidenceStore(output)
    report = store.read_json(store.checked_file("report.json"))
    if report.get("schema") != 1 or report.get("interface") not in IP_INTERFACES:
        raise ValueError("unsupported PPA snapshot")
    if profile not in SYNTHESIS_PROFILES or profile not in report.get("profiles", []):
        raise ValueError(f"unknown candidate: {profile}")
    rows = [row for row in report.get("trials", []) if row.get("profile") == profile]
    if len(rows) != 1:
        raise ValueError(f"expected exactly one recorded trial for {profile}")
    row = rows[0]
    if not (row.get("valid") and row.get("feasible")
            and row.get("power_scenarios", {}).get("vectorless", {}).get("valid")):
        raise ValueError(f"{profile}: no complete setup-feasible PPA result")
    trial = Workspace(store.run_dir / "trials" / profile).root
    raw_store = EvidenceStore(trial)
    raw = raw_store.read_json(raw_store.checked_file("trial.json"))
    common = dict(action="show", run_dir=trial, interface=report["interface"], project_root=project)
    results = {"syn": SynAPI().execute(SynRequest(**common)).as_dict(),
               "sta": StaAPI().execute(StaRequest(**common)).as_dict(),
               "power": {"vectorless": PowerEstimateAPI().execute(PowerEstimateRequest(**common)).as_dict()}}
    for key, actual, recorded in (("syn", results["syn"], raw.get("syn", {})),
                                  ("sta", results["sta"], raw.get("sta", {})),
                                  ("vectorless", results["power"]["vectorless"],
                                   raw.get("power", {}).get("vectorless", {}))):
        if not current(actual) or any(actual.get(field) != recorded.get(field) for field in
                                      ("stage", "status", "details")):
            raise ValueError(f"{profile}/{key}: result no longer matches current verified trial")
    measured = summarize_trial(profile, results, tuple(report["timing_corners"]))
    if not (measured["valid"] and measured["feasible"] and measured["power_scenarios"]["vectorless"]["valid"]):
        raise ValueError(f"{profile}: current results do not meet selection criteria")
    for key in ("area", "cells", "setup_ws_ns", "setup_tns_ns", "setup_violations", "hold_ws_ns"):
        if measured[key] != row.get(key):
            raise ValueError(f"{profile}: snapshot metric differs from current result: {key}")
    if measured["power_scenarios"]["vectorless"] != row["power_scenarios"]["vectorless"]:
        raise ValueError(f"{profile}: snapshot vectorless power differs from current result")
    return trial
