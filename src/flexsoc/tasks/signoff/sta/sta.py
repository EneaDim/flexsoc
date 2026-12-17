"""Static timing analysis and normalization of native OpenSTA reports."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from flexsoc.tasks.core.asic import StageResult, require_files, write_json
from flexsoc.tasks.signoff.common import AnalysisRequest, AnalysisTask
from flexsoc.tasks.design.rtl.sdc.sdc import Sdc, SdcRequest
from flexsoc.tasks.signoff.opensta import context, execute_sta


FLOAT = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"


@dataclass(frozen=True)
class StaRequest(AnalysisRequest):
    """Select a sta action on the requested netlist context."""


@dataclass(frozen=True)
class StaResult(StageResult):
    """Report sta outcome, artifacts and evidence."""


def _metric(text: str, pattern: str, name: str, cast):
    """Require one finite native metric; never turn missing data into zero."""
    matches = re.findall(pattern, text, re.M | re.I)
    if len(matches) != 1:
        raise ValueError(f"OpenSTA report lacks unique {name}")
    value = cast(matches[0])
    if not math.isfinite(value):
        raise ValueError(f"nonfinite timing metric: {name}")
    return value


def corner_metrics(text: str) -> dict:
    """Read exact native graph, electrical and constraint counters."""
    keys = ("constraint_ok", "constraint_review_ok", "clock_count", "timing_endpoints", "max_slew_violations",
            "max_capacitance_violations", "max_fanout_violations")
    values = {key: _metric(text, rf"^{key}=(\d+)$", key, int) for key in keys}
    if any(values[key] not in (0, 1) for key in ("constraint_ok", "constraint_review_ok")):
        raise ValueError("invalid constraint status")
    return values


def reset_delay_exemptions(config: dict, sdc: str) -> list[str]:
    """Use existing reset intent notes in the accepted SDC, not port names."""
    lines = set(sdc.splitlines())
    return sorted({domain["reset"] for domain in config.get("clock_domains", [])
                   if domain.get("reset") and
                   f"# Reset: {domain['reset']}: {domain.get('reset_polarity', 'unspecified')}, "
                   f"domain {domain['name']}; EXEMPT from data I/O delay" in lines})


def constraint_review(text: str, native_ok: int, exempt_ports: list[str]) -> dict:
    """Classify only explicitly accepted reset input-delay diagnostics.

    Preserve the native status and fail closed on unknown diagnostics or an
    incomplete verbose port list. This does not create SDC exceptions.
    """
    result = {"constraint_review_status": "PASS" if native_ok else "REVIEW",
              "exempt_input_delay_ports": []}
    if native_ok or not exempt_ports:
        return result
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    units = r"(?:time|capacitance|resistance|voltage|current|power|distance)\s+\S+"
    while lines and re.fullmatch(units, lines[0]):
        lines.pop(0)
    if not lines:
        return result
    match = re.fullmatch(r"Warning: There (?:is|are) (\d+) input ports? missing set_input_delay\.", lines[0])
    ports = lines[1:]
    if (match and int(match[1]) == len(ports) > 0 and len(set(ports)) == len(ports)
            and set(ports) <= set(exempt_ports)):
        result.update(constraint_review_status="ADVISORY", exempt_input_delay_ports=ports)
    return result


def path_time(check: dict, key: str) -> float | None:
    """Convert optional finite native SI time quantities into nanoseconds."""
    value = check.get(key)
    return value * 1e9 if type(value) in (int, float) and math.isfinite(value) else None


def data_path_details(check: dict) -> dict:
    """Measure the exact data segment, excluding any expanded launch clock path."""
    points = check.get("source_path")
    if not isinstance(points, list) or not all(isinstance(point, dict) for point in points):
        return {}
    starts = [i for i, point in enumerate(points) if point.get("pin") == check["startpoint"]]
    ends = [i for i, point in enumerate(points) if point.get("pin") == check["endpoint"]]
    if len(starts) != 1 or len(ends) != 1 or starts[0] > ends[0]:
        return {}
    segment = points[starts[0]:ends[0] + 1]
    if any("instance" not in point for point in segment):
        return {"start_net": segment[0].get("net"), "end_net": segment[-1].get("net")}
    boundaries = {segment[0].get("instance"), segment[-1].get("instance")}
    instances = {point.get("instance") for point in segment if point.get("instance")}
    return {"intermediate_instances": len(instances - boundaries),
            "start_net": segment[0].get("net"), "end_net": segment[-1].get("net")}


def mapped_pin_aliases(document: dict, top: str) -> dict:
    """Resolve visible scalar/bit net aliases by exact flat mapped connectivity.

    This is not a claim of RTL equivalence or source-line attribution. A pin
    with several visible aliases retains all of them; unknown hierarchy stays
    unresolved. Yosys bit identifiers are local to the selected module.
    """
    module = document.get("modules", {}).get(top, {})
    by_bit = {}
    for name, net in module.get("netnames", {}).items():
        if net.get("hide_name") or name.startswith("$"):
            continue
        bits = net.get("bits", [])
        for i, bit in enumerate(bits):
            if type(bit) is not int:
                continue
            offset = net.get("offset", 0)
            index = offset + (len(bits) - i - 1 if net.get("upto") else i)
            alias = name if len(bits) == 1 and not offset else f"{name}[{index}]"
            by_bit.setdefault(bit, set()).add(alias)
    ordered = {bit: sorted(names) for bit, names in by_bit.items()}
    del by_bit
    aliases = {}
    for instance, cell in module.get("cells", {}).items():
        for port, bits in cell.get("connections", {}).items():
            if len(bits) == 1 and type(bits[0]) is int and bits[0] in ordered:
                aliases[f"{instance}/{port}"] = ordered[bits[0]].copy()
    return aliases


def native_paths(document: dict, mode: str, aliases: dict | None = None) -> list[dict]:
    """Normalize bounded native JSON paths; OpenSTA stores times in seconds."""
    if not isinstance(document, dict) or not isinstance(document.get("checks"), list):
        raise ValueError("invalid OpenSTA path JSON")
    paths = []
    for check in document["checks"]:
        if not isinstance(check, dict) or check.get("path_type") != ("max" if mode == "setup" else "min"):
            raise ValueError("unexpected OpenSTA timing check type")
        fields = ("startpoint", "endpoint", "path_group", "type")
        if any(not isinstance(check.get(key), str) or not check[key] for key in fields):
            raise ValueError("incomplete OpenSTA timing path identity")
        slack = check.get("slack")
        if type(slack) not in (int, float) or not math.isfinite(slack):
            raise ValueError("missing or nonfinite OpenSTA path slack")
        paths.append({"startpoint": check["startpoint"], "endpoint": check["endpoint"],
                      "group": check["path_group"], "type": check["type"],
                      "source_clock": check.get("source_clock"), "target_clock": check.get("target_clock"),
                      "slack_ns": slack * 1e9,
                      "arrival_ns": path_time(check, "data_arrival_time"),
                      "required_ns": path_time(check, "required_time"),
                      **data_path_details(check),
                      "start_aliases": (aliases or {}).get(check["startpoint"], []),
                      "end_aliases": (aliases or {}).get(check["endpoint"], [])})
    return paths


def timing_metrics(text: str, stage: str, mode: str, constraints: dict, paths: list[dict]) -> dict:
    """Classify exact global timing metrics and the separately bounded path report."""
    delay = "max" if mode == "setup" else "min"
    result = {key: _metric(text, rf"^\s*{label}\s+{delay}\s+({FLOAT})\s*$", key, float)
              for key, label in (("wns", "wns"), ("tns", "tns"))}
    count = _metric(text, r"^violating_endpoints=(\d+)$", "violating endpoints", int)
    # No constrained paths means no meaningful worst slack. Do not present an
    # OpenSTA infinity/sentinel as a very large positive timing margin.
    result["worst_slack_ns"] = (_metric(text, rf"^\s*worst slack\s+{delay}\s+({FLOAT})\s*$", "worst slack", float)
                                if paths else None)
    if not paths and count:
        raise ValueError("violating endpoints without a reported path")
    role = "advisory" if stage == "post_syn" and mode == "hold" else "gating"
    violation = (result["worst_slack_ns"] is not None and result["worst_slack_ns"] < 0
                 or result["wns"] < 0 or result["tns"] < 0 or count > 0)
    status = ("FAIL" if not constraints["constraint_ok"] or (violation and role == "gating") else
              "REVIEW" if not paths else "ADVISORY" if violation else "PASS")
    return {**result, "status": status, "role": role, "violating_endpoints": count,
            "reported_paths": len(paths), "paths": paths, "units": "ns"}


def run_timing(work: Path, values: dict, *, write_sdf: bool = False, aliases: dict | None = None) -> dict:
    """Execute a single corner, retaining native reports and structured QoR."""
    values = {**values, "mode": "setup_hold"}
    sdf = work / "timing.sdf"
    execute_sta(work, {**values, "write_sdf": write_sdf, "sdf_file": str(sdf), "divider": "/"},
                "signoff/sta/run.tcl.j2", "sta")
    report = work / "metrics.rpt"
    require_files(report, work / "checks.rpt", work / "clocks.rpt", work / "electrical.rpt")
    metrics = corner_metrics(report.read_text(encoding="utf-8"))
    review = constraint_review((work / "checks.rpt").read_text(encoding="utf-8"),
                               metrics["constraint_review_ok"], values.get("input_delay_exempt_ports", []))
    modes = {}
    for mode in ("setup", "hold"):
        detail, paths = work / f"{mode}.rpt", work / f"{mode}_paths.json"
        require_files(detail, paths)
        normalized = native_paths(json.loads(paths.read_text(encoding="utf-8")), mode, aliases)
        modes[mode] = {**timing_metrics(detail.read_text(encoding="utf-8"), values["stage"], mode, metrics, normalized),
                       "corner": values["corner"], "report": str(detail), "paths_json": str(paths)}
    electrical = any(metrics[key] for key in ("max_slew_violations", "max_capacitance_violations", "max_fanout_violations"))
    status = timing_status([*(row["status"] for row in modes.values() if row["status"] != "ADVISORY"),
                            "FAIL" if electrical and values["stage"] == "post_impl" else "REVIEW" if electrical else "PASS",
                            "REVIEW" if review["constraint_review_status"] == "REVIEW" else "PASS"])
    result = {**metrics, **review, "status": status, "corner": values["corner"], "modes": modes, "script": str(work / "sta.tcl"),
              "stage": values["stage"], "top": values["top"], "pdk": values["pdk"],
              "clock_network": values["clock_network"], "interconnect": values["interconnect"],
              "path_limit_per_group": values["endpoint_group_limit"], "log": str(work / "sta.log"),
              "checks_report": str(work / "checks.rpt"), "clocks_report": str(work / "clocks.rpt"),
              "electrical_report": str(work / "electrical.rpt")}
    if write_sdf:
        require_files(sdf)
        result["sdf"] = str(sdf)
    if values["stage"] == "post_impl":
        require_files(work / "parasitics.rpt")
        result["parasitics_report"] = str(work / "parasitics.rpt")
    write_json(work / "qor.json", result)
    return result


def summarize_timing(work: Path, corners: dict) -> dict:
    """Aggregate worst corners without summing the same endpoints across corners."""
    modes = {}
    for mode in ("setup", "hold"):
        rows = [data["modes"][mode] for data in corners.values() if "modes" in data]
        if len(rows) != len(corners) or not rows:
            modes[mode] = {"status": "FAIL", "reason": "one or more corners did not complete"}
            continue
        worst = min(rows, key=lambda row: row["worst_slack_ns"] if row["worst_slack_ns"] is not None else math.inf)
        modes[mode] = {**worst, "status": timing_status(row["status"] for row in rows),
                       "max_violating_endpoints": max(row["violating_endpoints"] for row in rows),
                       "worst_tns_ns": min(row["tns"] for row in rows)}
    result = {"status": timing_status([*(row["status"] for row in modes.values() if row["status"] != "ADVISORY"),
                                      *(data["status"] for data in corners.values())]), "modes": modes,
              "corners": corners, "qor": str(work / "qor.json"), "summary": str(work / "summary.rpt")}
    reasons = []
    for name, corner in corners.items():
        if corner["status"] != "FAIL":
            continue
        if "modes" not in corner:
            reasons.append(f"{name}: {corner.get('reason', 'incomplete timing analysis')}")
            continue
        if not corner.get("constraint_ok"):
            reasons.append(f"{name}: incomplete core constraints")
        for mode, row in corner["modes"].items():
            if row["status"] == "FAIL":
                reasons.append(f"{name}/{mode}: WS={row['worst_slack_ns']} ns, violating endpoints={row['violating_endpoints']}")
        if not any(reason.startswith(f"{name}:") or reason.startswith(f"{name}/") for reason in reasons):
            reasons.append(f"{name}: gating timing or electrical checks failed")
    if reasons:
        result["reason"] = "; ".join(reasons)
    lines = ["FlexSoC STA — timing in ns; counts are per corner, not summed."]
    for name, corner in corners.items():
        if "modes" not in corner:
            lines.append(f"{name}: FAIL — {corner.get('reason', 'incomplete')}")
            continue
        if corner.get("exempt_input_delay_ports"):
            lines.append(f"{name} advisory missing input delay: {', '.join(corner['exempt_input_delay_ports'])}")
        for mode, row in corner["modes"].items():
            lines.append(f"{name} {mode} {row['status']} ({row['role']}) WS={row['worst_slack_ns']} "
                         f"WNS={row['wns']:.6f} TNS={row['tns']:.6f} "
                         f"violating endpoints={row['violating_endpoints']} reported paths={row['reported_paths']}")
    for name, corner in corners.items():
        for mode, row in corner.get("modes", {}).items():
            lines.append(f"\n{name} / {mode} — reported paths (ns)")
            for path in sorted(row["paths"], key=lambda item: item["slack_ns"]):
                lines.append(f"  {path['startpoint']} -> {path['endpoint']} "
                             f"group={path['group']} slack={path['slack_ns']:.3f} "
                             f"arrival={path.get('arrival_ns')} required={path.get('required_ns')} "
                             f"intermediate_instances={path.get('intermediate_instances')}")
    (work / "summary.rpt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(work / "qor.json", result)
    return result


def timing_status(statuses) -> str:
    """Keep incomplete or failed corners visible in aggregate timing status."""
    states = set(statuses)
    if not states or not states <= {"PASS", "REVIEW", "ADVISORY"}:
        return "FAIL"
    if "REVIEW" in states:
        return "REVIEW"
    return "ADVISORY" if "ADVISORY" in states else "PASS"


def timing_comparison(before: dict, after: dict) -> dict:
    """Compare current constrained corner results, never fabricate missing metrics."""
    rows = []
    if any(item.get("freshness") != "CLEAN" or item.get("integrity") != "VERIFIED"
           for item in (before, after)):
        return {"status": "UNAVAILABLE", "reason": "current verified STA results required", "rows": []}
    for name in sorted(before.get("corners", {}).keys() & after.get("corners", {}).keys()):
        left, right = before["corners"][name], after["corners"][name]
        if (not left.get("constraint_ok") or not right.get("constraint_ok")
                or any(left.get(key) != right.get(key) for key in ("top", "pdk"))):
            continue
        for mode in ("setup", "hold"):
            a, b = left.get("modes", {}).get(mode, {}), right.get("modes", {}).get(mode, {})
            for key in ("worst_slack_ns", "wns", "tns", "violating_endpoints"):
                x, y = a.get(key), b.get(key)
                if type(x) in (int, float) and type(y) in (int, float) and math.isfinite(x) and math.isfinite(y):
                    rows.append({"corner": name, "mode": mode, "metric": key,
                                 "post_syn": x, "post_impl": y, "delta": y - x})
    return {"status": "AVAILABLE" if rows else "UNAVAILABLE", "rows": rows,
            "semantics": "Engineering evolution: ideal versus propagated/extracted context; not identical physical constraints."}


class StaTask(AnalysisTask[StaResult]):
    """Own the sta analysis without invoking another Task."""

    analysis = 'sta'
    result_type = StaResult
    native_tools = ('sta',)
    template_names = (
        'sta/run.tcl.j2',
        'opensta/header.tcl.j2',
        'opensta/common.tcl.j2',
        'opensta/sta_routed.tcl.j2',
        'opensta/complete.tcl.j2',
        'sta/sta.tcl.j2',
        'sta/sdf.tcl.j2',
    )
    source_names = ('sta/sta.py', 'opensta.py')
    workload = False
    blocked_on_inputs = False

    def defaults(self) -> dict:
        """Return only settings consumed by this analysis."""
        return {'sdf': False, 'path_limit': 10}

    def configuration(self) -> dict:
        """Validate the authored SDF and detailed timing path policy."""
        cfg = self.store.read_json(self.settings)
        if set(cfg) == {"sdf"}:
            cfg = {**cfg, "path_limit": 10}
        if set(cfg) != set(self.defaults()):
            raise ValueError("invalid sta settings; use the stage setup scaffold")
        if type(cfg["sdf"]) is not bool:
            raise ValueError("sdf must be a boolean")
        if type(cfg["path_limit"]) is not int or not 1 <= cfg["path_limit"] <= 1000:
            raise ValueError("path_limit must be an integer from 1 to 1000")
        return {**cfg, "test": self.request.test}

    def prepare(self, cfg, tech, artifacts, syn, inputs, external) -> dict:
        """Read reset intent from the accepted Config and SDC already in inputs."""
        sdc = Sdc(SdcRequest(run_dir=self.root, interface=self.request.interface, project_root=self.project))
        return {"input_delay_exempt_ports": reset_delay_exemptions(
            self.config.read(), sdc.constraints.read_text(encoding="utf-8"))}

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Produce the native analysis or correlate the recorded reports."""
        corners = {}
        aliases = (mapped_pin_aliases(json.loads(artifacts["json"].read_text(encoding="utf-8")), self.top)
                   if self.request.stage == "post_syn" and "json" in artifacts else {})
        for corner, liberty in tech.timing_corners.items():
            folder = work / corner
            try:
                ctx = context(folder, self.top, self.request.stage, liberty, artifacts["netlist"],
                              artifacts["sdc"], artifacts.get("spef"), corner, "setup")
                ctx.update(endpoint_group_limit=cfg["path_limit"], pdk=tech.name, variant=self.request.interface,
                           input_delay_exempt_ports=prepared["input_delay_exempt_ports"])
                corners[corner] = run_timing(folder, ctx, write_sdf=cfg["sdf"], aliases=aliases)
            except (OSError, RuntimeError, ValueError) as exc:
                corners[corner] = {"status": "FAIL", "reason": str(exc)}
        return summarize_timing(work, corners)
