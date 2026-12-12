"""Reconcile authored clock/reset intent against Slang Graph boundary observations.

Graph observations are not a replacement for Config. Only top-level inputs can
be driven. Output ports are ordinary observed signals, irrespective of names.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BoundaryIssue:
    """One mismatch between explicit intent and observed RTL boundary facts."""

    code: str
    signal: str
    detail: str

    def __str__(self) -> str:
        """Return a diagnostic suitable for each consuming stage."""
        return f"{self.code}: {self.signal}: {self.detail}"


def discovered_domains(ports: tuple[dict, ...] | list[dict],
                       events: tuple[dict, ...] | list[dict]) -> tuple[dict, ...]:
    """Suggest primary input clocks and only uniquely observed async reset bindings."""
    candidates = []
    for port in ports:
        if port.get("direction") != "input" or port.get("role") != "clock-candidate":
            continue
        clock = port["name"]
        domain = {"name": clock, "clock": clock}
        resets = [p["name"] for p in ports if p.get("direction") == "input"
                  and p.get("role") == "reset-candidate" and clock in p.get("reset_sources", ())]
        if len(resets) == 1:
            edges = {e["edge"] for e in events if e.get("port") == resets[0]
                     and e.get("role") == "reset-candidate"}
            if edges == {"negedge"} or edges == {"posedge"}:
                domain.update(reset=resets[0], reset_polarity=("active_low" if edges == {"negedge"}
                                                              else "active_high"))
        candidates.append(domain)
    return tuple(candidates)


def reconcile_domains(domains: list[dict], ports: tuple[dict, ...] | list[dict],
                      events: tuple[dict, ...] | list[dict] = ()) -> tuple[BoundaryIssue, ...]:
    """Return deterministic, non-mutating diagnostics for Config vs Slang Graph.

    A definitive input clock candidate missing from Config is an error. An
    ambiguous edge is reported but not guessed to be a clock or reset.
    """
    boundary = {str(p["name"]): p for p in ports}
    clocks = {str(d["clock"]) for d in domains}
    resets = {str(d["reset"]) for d in domains if d.get("reset")}
    issues = []
    # Only observed asynchronous reset events with an identified guard are
    # evidence of assertion edges. Synchronous reset intent remains authored.
    reset_edges: dict[str, set[str]] = {}
    for event in events:
        if event.get("role") == "reset-candidate":
            reset_edges.setdefault(event["port"], set()).add(event["edge"])
    for clock in sorted(clocks):
        port = boundary.get(clock)
        if port is None or port.get("direction") != "input":
            issues.append(BoundaryIssue("INVALID_CLOCK_INPUT", clock, "configured clock must be a top-level input"))
        elif port.get("role") == "reset-candidate":
            issues.append(BoundaryIssue("CLOCK_RESET_CONFLICT", clock, "Graph identifies reset usage"))
    for reset in sorted(resets):
        port = boundary.get(reset)
        if port is None or port.get("direction") != "input":
            issues.append(BoundaryIssue("INVALID_RESET_INPUT", reset, "configured reset must be a top-level input"))
        elif port.get("role") == "clock-candidate":
            issues.append(BoundaryIssue("RESET_CLOCK_CONFLICT", reset, "Graph identifies clock usage"))
    for domain in domains:
        reset = domain.get("reset")
        if not reset or boundary.get(reset, {}).get("role") != "reset-candidate":
            continue
        expected = {"active_low": "negedge", "active_high": "posedge"}.get(domain.get("reset_polarity"))
        edges = reset_edges.get(reset, set())
        if expected and edges and edges != {expected}:
            issue = BoundaryIssue("RESET_POLARITY_CONFLICT", reset,
                                  f"Config expects {expected}; Graph observes {', '.join(sorted(edges))}")
            if issue not in issues:
                issues.append(issue)
    for domain in domains:
        clock, reset = domain["clock"], domain.get("reset")
        observed = {p["name"] for p in ports if p.get("direction") == "input"
                    and p.get("role") == "reset-candidate" and clock in p.get("reset_sources", ())}
        if observed and reset not in observed:
            issues.append(BoundaryIssue("RESET_ASSOCIATION_CONFLICT", clock,
                                        f"Config reset {reset or 'unspecified'}; Graph observes {', '.join(sorted(observed))}"))
    for name, port in sorted(boundary.items()):
        if port.get("direction") != "input":
            continue
        role = port.get("role")
        if role == "clock-candidate" and name not in clocks:
            issues.append(BoundaryIssue("UNCONFIGURED_CLOCK", name, "input clock detected by Slang Graph; declare it in Config"))
        elif role == "reset-candidate" and name not in resets:
            issues.append(BoundaryIssue("UNCONFIGURED_RESET", name, "input reset detected by Slang Graph; declare it in Config"))
        elif role == "edge-ambiguous" and name not in clocks and name not in resets:
            issues.append(BoundaryIssue("AMBIGUOUS_EDGE", name, "cannot infer clock or reset; inspect RTL and Config"))
    return tuple(issues)


def require_consistent_domains(domains: list[dict], ports: tuple[dict, ...] | list[dict],
                               events: tuple[dict, ...] | list[dict] = ()) -> None:
    """Require a complete explicit Config for TB driving; never guess periods."""
    issues = reconcile_domains(domains, ports, events)
    if issues:
        raise ValueError("Config/Slang Graph clock/reset mismatch: " + "; ".join(map(str, issues)))
