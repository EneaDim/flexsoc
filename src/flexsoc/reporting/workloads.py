"""Read recorded workload analysis and historical exploration snapshots."""
import json
from pathlib import Path

from flexsoc.reporting.asic import power_document, power_instances, recorded_details
from flexsoc.reporting.core import report, table, tree
from flexsoc.tasks.core.evidence.store import EvidenceStore


def recorded_activity(workspace: Path, data: dict, stage: str, interface: str, test: str) -> dict:
    """Resolve VCD identity only through the input inventory of this analysis."""
    if not recorded_details(data):
        return {"status": "UNAVAILABLE"}
    store = EvidenceStore(workspace)
    entry = store.inspect_one(data["stage"] + "/execution")
    if entry.state != "RECORDED" or entry.integrity != "VERIFIED":
        return {"status": "UNAVAILABLE"}
    name = f"signoff/{stage}/{interface}/gls/{test}/execution/summary.json"
    context = {"status": "UNAVAILABLE", "gls_summary_sha256": entry.inputs.get(name)}
    try:
        path = store.checked_file(name)
        if name not in entry.inputs or store.sha256(path) != entry.inputs[name]:
            return context
        wave = store.read_json(path)
        activity = Path(wave["wave"])
        if activity.is_absolute():
            activity = activity.relative_to(workspace)
        key = activity.as_posix()
        store.checked_file(key)
        if key not in entry.inputs or wave.get("status") != "PASS":
            return context
        context.update(status="RECORDED", activity_file=key, activity_sha256=entry.inputs[key],
                       activity_scope=wave.get("scope"), trace_window=wave.get("trace_window"),
                       activity_changed=key in entry.changes)
        netlist = recorded_details(data).get("netlist")
        if netlist:
            path = Path(netlist)
            if path.is_absolute():
                path = path.relative_to(workspace)
            context["netlist_sha256"] = entry.inputs.get(path.as_posix())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        context["reason"] = str(exc)
    return context


def fusion_document(data: dict, stage: str, test: str) -> dict:
    """Present the recorded timing/power join without recalculating it."""
    details = recorded_details(data)
    return report("fusion", "Timing and power fusion", {**data, "details": details}, [
        tree("Correlation and activity context", {k: v for k, v in details.items()
             if k not in {"paths", "hotspots"}}),
        table("Correlated timing paths", details.get("paths", []), chart=("endpoint", "matched_instance_power_w")),
        table("Recorded power hotspots (W)", details.get("hotspots", []), chart=("instance", "total_w"))],
        context={"stage": stage, "workload": test, "corner": details.get("corner")},
        limitations=("Average matched instance power is not marginal path energy.",
                     "Paths may share instances; do not sum path powers. Unmatched cells are not imputed."))


def workload_review(kind: str, workspace: Path, project: Path, interface: str, stage: str, test: str) -> dict:
    """Read a workload-specific public result and its existing activity provenance."""
    from flexsoc.api.signoff.power_analysis import PowerAnalysisAPI, PowerAnalysisRequest
    from flexsoc.api.signoff.fusion import FusionAPI, FusionRequest

    api, request = {"power_analysis": (PowerAnalysisAPI, PowerAnalysisRequest),
                    "fusion": (FusionAPI, FusionRequest)}[kind]
    data = api().execute(request(action="show", run_dir=workspace, project_root=project,
                                 interface=interface, stage=stage, test=test)).as_dict()
    if kind == "fusion":
        return fusion_document(data, stage, test)
    instances, note = power_instances(workspace, data)
    document = power_document(data, stage, instances, note, workload=True)
    document["context"]["workload"] = test
    document["sections"].append(tree("Recorded activity identity", recorded_activity(
        workspace, data, stage, interface, test), note="Hashes belong to the selected analysis input inventory."))
    return document


def ppa_review(path: Path, workspace: Path, interface: str) -> dict:
    """Present a saved exploration as historical data, not current workspace Evidence."""
    if path.is_dir():
        path = path / "report.json"
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("unsafe exploration snapshot path")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=EvidenceStore.unique_object)
    if (data.get("schema") != 1 or data.get("source") != str(workspace)
            or data.get("interface") != interface or not isinstance(data.get("trials"), list)
            or not isinstance(data.get("power_scenarios"), list)):
        raise ValueError("exploration schema or scope mismatch")
    rows = [{k: t.get(k) for k in ("profile", "syn_status", "sta_status", "setup_status", "valid",
             "feasible", "area", "area_unit", "cells", "setup_ws_ns", "hold_ws_ns", "setup_tns_ns",
             "setup_violations")} for t in data["trials"]]
    sections = [table("Recorded candidates", rows, chart=("profile", "setup_ws_ns"))]
    for scenario in data["power_scenarios"]:
        key = scenario["id"]
        powers = [{"profile": t["profile"], **t.get("power_scenarios", {}).get(key, {}),
                   "recorded_pareto": t["profile"] in data.get("pareto_by_scenario", {}).get(key, [])}
                  for t in data["trials"]]
        sections.append(table(f"Power scenario: {key}", powers, chart=("profile", "total_w")))
    sections.append(tree("Mapped candidate hierarchies", {t["profile"]: t.get("hierarchy") for t in data["trials"]}))
    return report("ppa", "Saved synthesis exploration", {"status": "HISTORICAL", "integrity": "UNVERIFIED",
                  "snapshot": data}, sections, context={"interface": interface, "pdk": data.get("pdk"),
                  "source": str(path)}, limitations=("Saved exploration JSON is not independently verified by this reader.",
                  "Pareto membership is recorded, not recomputed. Different power scenarios are separate.",
                  "The original specialized exploration HTML retains its interactive trade-off explorer."))
