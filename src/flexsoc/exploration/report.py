"""Normalize comparable synthesis trials and render an offline engineering report."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path

from flexsoc.reporting.core import embedded_json
from flexsoc.tasks.signoff.power import instance_power
from flexsoc.tasks.syn.qor import mapped_qor
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.pdk.liberty import liberty_groups, liberty_attr
from flexsoc.templates.engine import templates

POWER_KEYS = ("internal_w", "switching_w", "leakage_w", "total_w")


def finite(value) -> bool:
    """Return whether a value is a finite numeric measurement, not a boolean."""
    return type(value) in (int, float) and math.isfinite(value)


def current(result: dict) -> bool:
    """Check the public Evidence dimensions before consuming stage metrics."""
    return (result.get("authored"), result.get("freshness"), result.get("integrity")) == (
        "CLEAN", "CLEAN", "VERIFIED")


def power_scenario(result: dict, scenario_id: str = "vectorless") -> dict:
    """Normalize one independent power scenario, preserving its origin and coverage."""
    data = result.get("details", {})
    kind = data.get("activity_source", "unknown")
    if kind == "primary_input_assumption":
        context_ok = all(finite(data.get(k)) and 0 <= data[k] <= 1 for k in ("activity", "duty"))
    elif kind in ("gate_vcd", "gate_saif"):
        # A future activity adapter must supply candidate-specific provenance.
        hashes = (data.get("activity_sha256"), data.get("netlist_sha256"))
        context_ok = (all(isinstance(h, str) and len(h) == 64 and
                          all(c in "0123456789abcdef" for c in h) for h in hashes)
                      and bool(data.get("workload")) and bool(data.get("activity_scope"))
                      and bool(data.get("trace_window")) and finite(data.get("annotated_percent"))
                      and 0 < data["annotated_percent"] <= 100)
    else:
        context_ok = False
    valid = (current(result) and result.get("status") == "GENERATED" and context_ok
             and bool(data.get("corner"))
             and all(finite(data.get(k)) and data[k] >= 0 for k in POWER_KEYS))
    return {"id": scenario_id, "kind": kind,
            "status": result.get("status", "NOT_RUN"), "valid": valid,
            "corner": data.get("corner"), "activity": data.get("activity"),
            "duty": data.get("duty"), "workload": data.get("workload"),
            "activity_artifact": data.get("activity_file"),
            "activity_scope": data.get("activity_scope"),
            "activity_sha256": data.get("activity_sha256"),
            "netlist_sha256": data.get("netlist_sha256"),
            "trace_window": data.get("trace_window"),
            "annotated_percent": data.get("annotated_percent"),
            "reason": data.get("reason") or (None if valid else "Incomplete or unverified power context"),
            **{key: data.get(key) if valid else None for key in POWER_KEYS}}


def summarize_trial(profile: str, results: dict, corners: tuple[str, ...]) -> dict:
    """Separate comparable PPA values from incomplete or failed producer results."""
    syn = results.get("syn", {})
    sta = results.get("sta", {})
    qor = syn.get("details", {}).get("qor_metrics", {})
    timing = sta.get("details", {}).get("corners", {})
    syn_ok = (current(syn) and syn.get("status") == "GENERATED"
              and qor.get("profile") == profile and qor.get("coverage") == "COMPLETE"
              and finite(qor.get("cell_area")))
    timing_ok = (current(sta) and bool(corners) and set(timing) == set(corners)
                 and all(finite(timing[c].get("modes", {}).get(m, {}).get(k))
                         for c in corners for m in ("setup", "hold")
                         for k in ("worst_slack_ns", "wns", "tns", "violating_endpoints")))
    setup = [timing[c]["modes"]["setup"] for c in corners] if timing_ok else []
    hold = [timing[c]["modes"]["hold"] for c in corners] if timing_ok else []
    feasible = bool(timing_ok and all(timing[c].get("constraint_ok") == 1 for c in corners)
                    and all(r["status"] == "PASS" and r["worst_slack_ns"] >= 0
                            and r["wns"] == 0 and r["tns"] == 0 and r["violating_endpoints"] == 0
                            for r in setup))
    scenarios = {key: power_scenario(value, key) for key, value in results.get("power", {}).items()}
    return {"profile": profile, "syn_status": syn.get("status", "NOT_RUN"),
            "sta_status": sta.get("status", "NOT_RUN"),
            "setup_status": ("PASS" if feasible else "FAIL") if timing_ok else "INCOMPLETE",
            "valid": bool(syn_ok and timing_ok), "feasible": bool(syn_ok and feasible),
            "area": qor.get("cell_area") if syn_ok else None, "cells": qor.get("cell_count") if syn_ok else None,
            "area_unit": qor.get("area_unit"), "setup_ws_ns": min((r["worst_slack_ns"] for r in setup), default=None),
            "setup_tns_ns": min((r["tns"] for r in setup), default=None),
            "setup_violations": max((r["violating_endpoints"] for r in setup), default=None),
            "hold_ws_ns": min((r["worst_slack_ns"] for r in hold), default=None),
            "corners": timing if current(sta) else {}, "power_scenarios": scenarios,
            "diagnostics": {k: v.get("details", {}).get("reason", "") for k, v in (("syn", syn), ("sta", sta))}}


def pareto(trials: list[dict], scenario: str) -> set[str]:
    """Find nondominated feasible points for one identical power scenario and corner."""
    points = []
    for t in trials:
        p = t["power_scenarios"].get(scenario, {})
        if t["feasible"] and p.get("valid"):
            key = (p.get("kind"), p.get("corner"), p.get("activity"), p.get("duty"),
                   p.get("workload"), json.dumps(p.get("trace_window"), sort_keys=True))
            points.append((t["profile"], (t["area"], -t["setup_ws_ns"], p["total_w"]), key))
    return {name for name, point, key in points if not any(
        other_key == key and all(a <= b for a, b in zip(other, point))
        and any(a < b for a, b in zip(other, point)) for _, other, other_key in points)}


def mapped_hierarchy(document: dict, top: str, liberty: Path, power: dict, timing: dict) -> dict:
    """Measure real mapped module scopes; aggregate only exact matching leaf instances."""
    modules = document["modules"]
    library = {name: liberty_attr(body, "area") for name, body in
               liberty_groups(liberty.read_text(encoding="utf-8"), "cell")}

    @lru_cache(maxsize=None)
    def area(module: str) -> dict:
        """Reuse verified leaf area for repeated instances of one module type."""
        return mapped_qor(document, module, liberty)

    def expand(module: str, prefix: str, ancestors: tuple[str, ...]) -> tuple[dict, set[str]]:
        """Walk only actual instantiated design modules, keeping exact leaf names."""
        if module in ancestors:
            raise ValueError(f"recursive hierarchy: {module}")
        children, leaves, direct = [], set(), Counter()
        for name, cell in modules[module].get("cells", {}).items():
            kind = cell["type"]
            instance = f"{prefix}/{name}" if prefix else name
            attrs = modules.get(kind, {}).get("attributes", {})
            blackbox = any(str(attrs.get(k, "0")).strip("0") for k in ("blackbox", "whitebox"))
            if kind not in library and kind in modules and not blackbox:
                child, child_leaves = expand(kind, instance, (*ancestors, module))
                children.append(child)
                leaves.update(child_leaves)
            else:
                direct[kind] += 1
                leaves.add(instance)
        qor = area(module)
        if len(leaves) != qor["cell_count"]:
            raise ValueError("ambiguous mapped leaf identities")
        scenarios = {}
        for key, values in power.items():
            matched = leaves & values.keys()
            scenarios[key] = {"matched_leaves": len(matched), "leaf_count": len(leaves),
                              **{k: sum(values[n][k] for n in sorted(matched)) if matched else None for k in POWER_KEYS}}
        sampled = {}
        for corner, values in timing.items():
            sampled[corner] = {}
            for mode, row in values.get("modes", {}).items():
                paths = [p for p in row.get("paths", []) if p["endpoint"].rpartition("/")[0] in leaves]
                sampled[corner][mode] = {"reported_capture_paths": len(paths),
                    "sample_worst_slack_ns": min((p["slack_ns"] for p in paths), default=None)}
        return {"path": prefix or top, "module": module, "cells": len(leaves), "area": qor["cell_area"],
                "coverage": qor["coverage"], "direct_cell_types": dict(sorted(direct.items())),
                "power_scenarios": scenarios, "sampled_timing": sampled, "children": children}, leaves

    tree, _ = expand(top, "", ())
    return {"method": "mapped_instance_identity", "flat": not tree["children"], "root": tree}


def hierarchy_for_trial(workspace: Path, results: dict, liberty: Path, row: dict) -> dict:
    """Read sealed mapped JSON and optional native instance-power reports."""
    syn = results["syn"]
    if not current(syn) or syn["status"] != "GENERATED":
        return {"method": "unavailable", "reason": "No current mapped netlist"}
    store = EvidenceStore(workspace)
    def sealed_artifact(result: dict, name: str) -> Path:
        """Consume only current artifacts explicitly included in the stage evidence."""
        entry = store.inspect_one(result["stage"] + "/execution")
        if (entry.state, entry.freshness, entry.integrity) != ("RECORDED", "CLEAN", "VERIFIED") or name not in entry.outputs:
            raise ValueError(f"unverified hierarchy artifact: {name}")
        return store.checked_file(name)

    mapped = sealed_artifact(syn, syn["details"]["artifacts"]["json"])
    power = {}
    for key, result in results.get("power", {}).items():
        name = result.get("details", {}).get("instance_report")
        if current(result) and result["status"] == "GENERATED" and name:
            path = sealed_artifact(result, Path(name).relative_to(workspace).as_posix())
            power[key] = instance_power(path.read_text(encoding="utf-8"))
    return mapped_hierarchy(store.read_json(mapped), syn["details"]["qor_metrics"]["top"],
                            liberty, power, row["corners"])


def write_report(root: Path, report: dict) -> None:
    """Write portable JSON and offline HTML; escape embedded JSON against markup injection."""
    report = {**report, "pareto_by_scenario": {s["id"]: sorted(pareto(report["trials"], s["id"]))
                                               for s in report["power_scenarios"]}}
    content = json.dumps(report, ensure_ascii=True, allow_nan=False, sort_keys=True)
    EvidenceStore(root).write(root / "report.json", (content + "\n").encode())
    render_snapshot(root, report)


def render_snapshot(root: Path, report: dict | None = None) -> None:
    """Refresh only the HTML presentation of an existing PPA snapshot."""
    store = EvidenceStore(root)
    if report is None:
        report = store.read_json(store.checked_file("report.json"))
    if report.get("schema") != 1 or not isinstance(report.get("trials"), list):
        raise ValueError("unsupported PPA snapshot")
    store.write(store.checked_file("index.html"), templates.render(
        "reporting/synthesis_exploration.html.j2", report_json=embedded_json(report)).encode())
