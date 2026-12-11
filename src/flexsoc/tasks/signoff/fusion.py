"""Correlate actual timing-path instances with power in the same workload context."""
from __future__ import annotations

import math
import re
from typing import Any

FLOAT_RE = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
PATH_START_RE = re.compile(r"(?=^Startpoint:)", re.MULTILINE)
PATH_PIN_RE = re.compile(r"^\s*(.*?)\s+([\^v])?\s*(\S+)\s+\(([^)]+)\)\s*$")
PATH_SLACK_RE = re.compile(r"^\s*(%s)\s+slack\s+\((MET|VIOLATED)\)" % FLOAT_RE.pattern, re.MULTILINE)

def timing_path_blocks(text: str) -> list[dict[str, Any]]:
    """Parse public ``report_checks`` text into paths and gate stages."""

    paths: list[dict[str, Any]] = []
    for block in PATH_START_RE.split(text):
        if not block.startswith("Startpoint:"):
            continue
        slack_match = PATH_SLACK_RE.search(block)
        if not slack_match:
            continue
        header: dict[str, str] = {}
        for key in ("Startpoint", "Endpoint", "Path Group", "Path Type"):
            match = re.search(rf"^{re.escape(key)}:\s*(.+)$", block, re.MULTILINE)
            header[key] = match.group(1).strip() if match else ""
        data = block.split("data arrival time", 1)[0]
        stages: list[dict[str, Any]] = []
        for line in data.splitlines():
            match = PATH_PIN_RE.match(line)
            if not match:
                continue
            prefix, _edge, pin, cell = match.groups()
            if "/" not in pin:
                continue
            numbers = [float(value) for value in FLOAT_RE.findall(prefix)]
            if not numbers:
                continue
            instance = pin.rsplit("/", 1)[0]
            if cell == "net":
                if stages and len(numbers) >= 2:
                    stages[-1]["fanout"], stages[-1]["capacitance"] = numbers[-2:]
                continue
            values: dict[str, float | None] = {
                "fanout": None,
                "capacitance": None,
                "slew": None,
                "delay": None,
                "arrival": None,
            }
            if len(numbers) >= 5:
                values.update(zip(values, numbers[-5:]))
            elif len(numbers) >= 3:
                values.update({"slew": numbers[-3], "delay": numbers[-2], "arrival": numbers[-1]})
            elif len(numbers) >= 2:
                values.update({"delay": numbers[-2], "arrival": numbers[-1]})
            if stages and stages[-1]["instance"] == instance:
                stage = stages[-1]
                stage["pins"].append(pin.rsplit("/", 1)[1])
                stage["cell"] = cell
                for key, value in values.items():
                    if value is not None:
                        stage[key] = value
            else:
                stages.append(
                    {
                        "instance": instance,
                        "cell": cell,
                        "pins": [pin.rsplit("/", 1)[1]],
                        **values,
                    }
                )
        paths.append(
            {
                "startpoint": header["Startpoint"],
                "endpoint": header["Endpoint"],
                "group": header["Path Group"],
                "type": header["Path Type"],
                "slack": float(slack_match.group(1)),
                "status": slack_match.group(2).lower(),
                "stages": stages,
                "raw": block.rstrip(),
            }
        )
    return paths


def correlate(text: str, instance_text: str) -> dict:
    """Join native path stages to exact instance-power rows, without guessing names."""
    instances = {}
    for line in instance_text.splitlines():
        columns = line.split()
        if len(columns) != 5:
            continue
        for values, name in ((columns[:4], columns[4]), (columns[1:], columns[0])):
            try:
                powers = tuple(map(float, values))
            except ValueError:
                continue
            if not all(math.isfinite(value) and value >= 0 for value in powers):
                raise ValueError(f"invalid instance power: {name}")
            if name.lower() in {"total", "sequential", "combinational", "macro", "pad", "group"}:
                continue
            instances[name] = dict(zip(("internal_w", "switching_w", "leakage_w", "total_w"), powers))
            break
    paths = timing_path_blocks(text)
    matches = 0
    for path in paths:
        names = {stage["instance"] for stage in path["stages"]}
        known = names & instances.keys()
        matches += len(known)
        path["matched_instances"] = sorted(known)
        path["unmatched_instances"] = sorted(names - known)
        path["matched_instance_power_w"] = sum(instances[name]["total_w"] for name in known)
        for stage in path["stages"]:
            stage["power"] = instances.get(stage["instance"])
    if not instances or not paths or not matches:
        raise ValueError("fusion requires native paths and nonempty exact instance-power matches")
    return {"paths": paths, "matched_stage_instances": matches, "instance_count": len(instances),
            "semantics": "sum of average matched cell power; not marginal path energy"}
