"""Present recorded ASIC QoR without re-executing synthesis or signoff."""
from pathlib import Path

from flexsoc.reporting.core import report, table, tree
from flexsoc.tasks.core.evidence.store import EvidenceStore


def recorded_details(data: dict) -> dict:
    """Return only intact recorded details; stale observations remain historical."""
    return data.get("details", {}) if data.get("integrity") == "VERIFIED" else {}


def sealed_output(workspace: Path, data: dict, name: str) -> Path:
    """Resolve one exact recorded output without accepting arbitrary artifact paths."""
    path = Path(name)
    if path.is_absolute():
        path = path.relative_to(workspace)
    store = EvidenceStore(workspace)
    entry = store.inspect_one(data["stage"] + "/execution")
    key = path.as_posix()
    if (entry.state != "RECORDED" or entry.integrity != "VERIFIED"
            or key not in entry.outputs or key in entry.changes):
        raise ValueError(f"not a verified recorded output: {key}")
    output = store.checked_file(key)
    if store.sha256(output) != entry.outputs[key]:
        raise ValueError(f"output changed during review: {key}")
    return output


def syn_document(data: dict, hierarchy: dict | None = None) -> dict:
    """Keep technology-defined area and mapped cell distribution explicit."""
    details = recorded_details(data)
    qor = details.get("qor_metrics", {})
    return report("syn", "Synthesis QoR", {**data, "details": details}, [
        tree("Technology mapping summary", {k: v for k, v in qor.items()
             if k not in {"cell_types", "cell_categories", "missing_area_cells"}}),
        table("Cell categories", [{"category": key, "count": count}
              for key, count in qor.get("cell_categories", {}).items()], chart=("category", "count")),
        table("Mapped cell distribution", [{"cell": key, "count": count}
              for key, count in qor.get("cell_types", {}).items()], chart=("cell", "count")),
        tree("Missing area cells", qor.get("missing_area_cells", {})),
        tree("Mapped hierarchy", hierarchy or {"method": "unavailable"},
             note="Only instantiated mapped scopes; flattened RTL attribution is not inferred."),
        tree("Recorded artifacts", details.get("artifacts", {}))],
        context={"interface": data.get("interface"), "pdk": qor.get("pdk"),
                 "profile": qor.get("profile"), "corner": qor.get("corner")}, limitations=(
            "Area is the recorded Liberty cell area, not placed die area or routed utilization.",
            "Generation is not functional or timing qualification."))


def syn_review(workspace: Path, project: Path, interface: str) -> dict:
    """Read the SYN API and reuse the exact mapped-hierarchy producer when current."""
    from flexsoc.api.syn import SynAPI, SynRequest
    from flexsoc.exploration.report import current, hierarchy_for_trial
    from flexsoc.tasks.core.pdk.views import accepted_technology

    data = SynAPI().execute(SynRequest(action="show", run_dir=workspace,
                                       project_root=project, interface=interface)).as_dict()
    hierarchy = None
    if current(data) and data["status"] == "GENERATED":
        try:
            tech = accepted_technology(EvidenceStore(workspace))
            hierarchy = hierarchy_for_trial(workspace, {"syn": data}, tech.liberty, {"corners": {}})
        except (OSError, ValueError, KeyError) as exc:
            hierarchy = {"method": "unavailable", "reason": str(exc)}
    return syn_document(data, hierarchy)


def timing_document(data: dict, stage: str) -> dict:
    """Preserve mode-specific gating, global timing metrics and bounded path samples."""
    details = recorded_details(data)
    corners = details.get("corners", {})
    metrics, paths, checks = [], [], []
    for name, corner in corners.items():
        checks.append({"corner": name, **{key: corner.get(key) for key in (
            "status", "reason", "clock_count", "timing_endpoints", "constraint_ok",
            "constraint_review_ok", "constraint_review_status", "exempt_input_delay_ports", "max_slew_violations", "max_capacitance_violations",
            "max_fanout_violations", "clock_network", "interconnect")}})
        for mode, row in corner.get("modes", {}).items():
            metrics.append({"corner_mode": f"{name} / {mode}", "corner": name, "mode": mode,
                            **{key: row.get(key) for key in ("status", "worst_slack_ns", "role",
                               "violating_endpoints", "reported_paths")},
                            "wns_ns": row.get("wns"), "tns_ns": row.get("tns")})
            paths.extend({**path, "corner": name, "mode": mode} for path in row.get("paths", []))
    return report("sta", "Static timing analysis", {**data, "details": details}, [
        table("Timing by corner and mode", metrics, chart=("corner_mode", "worst_slack_ns")),
        table("Constraint and electrical checks", checks),
        table("Critical path explorer", paths, ("corner", "mode", "startpoint", "endpoint", "group",
              "source_clock", "target_clock", "slack_ns", "arrival_ns", "required_ns",
              "intermediate_instances", "start_net", "end_net", "start_aliases", "end_aliases"),
              chart=("endpoint", "slack_ns"), note="Only the recorded bounded path sample, not all timing endpoints."),
        tree("Recorded timing details", corners)], context={"interface": data.get("interface"), "stage": stage},
        limitations=("Timing units are ns. Counts are per corner; they must not be summed across corners.",
                     "Post-synthesis hold is advisory according to the native stage policy; post-implementation checks are distinct."))


def power_document(data: dict, stage: str, instances: dict | None = None,
                   instance_note: str = "", *, workload: bool = False) -> dict:
    """Display signed instance model values and the actual activity context separately."""
    details = recorded_details(data)
    terms = [{"component": key.removesuffix("_w"), "power_w": details[key]}
             for key in ("internal_w", "switching_w", "leakage_w", "total_w") if key in details]
    rows = [{"instance": name, **row} for name, row in (instances or {}).items()]
    context = {"interface": data.get("interface"), "stage": stage, "corner": details.get("corner"),
               "activity_source": details.get("activity_source")}
    if workload:
        context["workload"] = details.get("workload")
    return report("power_analysis" if workload else "power_estimate",
                  "Workload power analysis" if workload else "Vectorless power estimate",
                  {**data, "details": details}, [
                      table("Power components (W)", terms, chart=("component", "power_w")),
                      tree("Activity and model context", details),
                      table("Instance power (W)", rows, chart=("instance", "total_w"), note=instance_note)],
                  context=context, limitations=(
                      "Power values are in watts. Signed Liberty instance contributions are preserved.",
                      "Vectorless estimates are not measured workload activity." if not workload else
                      "Only the recorded workload, trace interval and activity coverage apply to this result."))


def power_instances(workspace: Path, data: dict) -> tuple[dict, str]:
    """Read a sealed instance report through the existing native parser, never impute power."""
    from flexsoc.tasks.signoff.power import instance_power

    name = recorded_details(data).get("instance_report")
    if not name:
        return {}, "No recorded instance-level report."
    try:
        path = sealed_output(workspace, data, name)
        return instance_power(path.read_text(encoding="utf-8")), "Exact mapped instance identities; no inferred RTL attribution."
    except (OSError, ValueError, KeyError) as exc:
        return {}, f"Instance report unavailable: {exc}"


def asic_review(kind: str, workspace: Path, project: Path, interface: str, stage: str) -> dict:
    """Read one public STA or Power Estimate result, including its independent Evidence."""
    from flexsoc.api.signoff.sta import StaAPI, StaRequest
    from flexsoc.api.signoff.power_estimate import PowerEstimateAPI, PowerEstimateRequest

    api, request = {"sta": (StaAPI, StaRequest), "power_estimate": (PowerEstimateAPI, PowerEstimateRequest)}[kind]
    data = api().execute(request(action="show", run_dir=workspace, project_root=project,
                                 interface=interface, stage=stage)).as_dict()
    if kind == "sta":
        return timing_document(data, stage)
    instances, note = power_instances(workspace, data)
    return power_document(data, stage, instances, note)
