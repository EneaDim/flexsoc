"""Collect native ORFS checkpoint metrics without executing additional EDA tools."""
import json
import math
from pathlib import Path


# Stable native metric keys, not guessed values from unrelated stage reports.
FINAL_KEYS = {
    "cell_area_um2": "finish__design__instance__area",
    "cell_count": "finish__design__instance__count",
    "utilization": "finish__design__instance__utilization",
    "setup_ws_ns": "finish__timing__setup__ws",
    "hold_ws_ns": "finish__timing__hold__ws",
    "setup_tns_ns": "finish__timing__setup__tns",
    "hold_tns_ns": "finish__timing__hold__tns",
    "wirelength_um": "detailedroute__route__wirelength",
    "route_drc_errors": "detailedroute__route__drc_errors",
}


def physical_qor(folder: Path) -> dict:
    """Retain checkpoint provenance and expose only unambiguous finite native scalars."""
    checkpoints, errors, values, sources = {}, {}, {}, {}
    for path in sorted(folder.glob("*.json")):
        try:
            # Some OpenROAD versions emit the same metric more than once. Reject
            # conflicting values instead of silently choosing a favourable one.
            pairs = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=list)
            if not isinstance(pairs, list):
                raise ValueError("not a metric object")
            metrics = {}
            conflicts = set()
            for key, value in pairs:
                if type(value) not in (int, float) or not math.isfinite(value):
                    continue
                if key in metrics and metrics[key] != value:
                    conflicts.add(key)
                metrics[key] = value
            for key in conflicts:
                metrics.pop(key, None)
            checkpoints[path.stem] = {"report": str(path), "metrics": metrics,
                                      "conflicting_keys": sorted(conflicts)}
            for label, key in FINAL_KEYS.items():
                expected = "6_report" if key.startswith("finish__") else "5_2_route"
                if path.stem == expected and key in metrics:
                    values[label], sources[label] = metrics[key], str(path)
        except (OSError, ValueError, TypeError) as exc:
            errors[path.name] = str(exc)
    missing = sorted(FINAL_KEYS.keys() - values.keys())
    return {"metrics": {key: values.get(key) for key in FINAL_KEYS}, "sources": sources,
            "checkpoints": checkpoints, "missing_metrics": missing, "report_errors": errors,
            "coverage": "COMPLETE" if not missing and not errors else "PARTIAL" if values else "UNAVAILABLE",
            "scope": "native ORFS engineering metrics; not foundry signoff"}


CHECKPOINT_PREFIXES = {
    "2_1_floorplan": "floorplan", "3_3_place_gp": "globalplace",
    "3_4_place_resized": "placeopt", "3_5_place_dp": "detailedplace",
    "4_1_cts": "cts", "5_1_grt": "globalroute", "6_report": "finish",
}


def intermediate_qor(checkpoints: dict, phases: list[dict]) -> list[dict]:
    """Expose unambiguous metrics only from successfully verified native phases."""
    verified = {p["target"] for p in phases if p["status"] in {"COMPLETED", "REUSED"}}
    rows = []
    for checkpoint, prefix in CHECKPOINT_PREFIXES.items():
        target = "finish" if checkpoint == "6_report" else checkpoint
        if target not in verified or checkpoint not in checkpoints:
            continue
        native = checkpoints[checkpoint]["metrics"]
        metrics = {label: native.get(key.replace("finish__", prefix + "__", 1))
                   for label, key in FINAL_KEYS.items() if key.startswith("finish__")}
        if any(value is not None for value in metrics.values()):
            rows.append({"checkpoint": checkpoint, "metrics": metrics,
                         "report": checkpoints[checkpoint]["report"]})
    return rows


def routing_diagnostics(path: Path) -> dict:
    """Read the final native congestion table and coded diagnostics, including failed runs."""
    import re

    if not path.is_file():
        return {}
    result: dict = {"report": str(path), "diagnostics": [], "layers": []}
    active = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "Final congestion report:" in line:
            active = True
            result["layers"] = []
            result.pop("total", None)
        diagnostic = re.match(r"\[(WARNING|ERROR) (GRT-\d+)\] (.*)", line)
        if diagnostic:
            severity, code, message = diagnostic.groups()
            result["diagnostics"].append({"severity": severity, "code": code, "message": message})
        if not active:
            continue
        row = re.fullmatch(r"\s*(\S+)\s+(\d+)\s+(\d+)\s+(\d+(?:\.\d+)?)%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*", line)
        if row:
            layer, resource, demand, usage, horizontal, vertical, overflow = row.groups()
            data = {"layer": layer, "resource": int(resource), "demand": int(demand),
                    "usage_percent": float(usage), "max_horizontal": int(horizontal),
                    "max_vertical": int(vertical), "overflow": int(overflow)}
            if layer == "Total":
                result["total"] = data
                active = False
            else:
                result["layers"].append(data)
    return result
