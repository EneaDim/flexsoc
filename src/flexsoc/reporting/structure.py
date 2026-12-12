"""Present structural RTL observations, SDC review and recorded lint diagnostics."""
from pathlib import Path

from flexsoc.reporting.core import relations, report, table, tree


def graph_document(data: dict, domains: list[dict]) -> dict:
    """Build views from verified recorded Graph facts and separately authored intent."""
    from flexsoc.tasks.design.rtl.graph.clock_reset import reconcile_domains

    intact = data.get("integrity") == "VERIFIED" and data.get("status") != "CORRUPT"
    if not intact:
        data = {**data, **{key: [] for key in ("ports", "events", "unresolved_events", "instances")},
                "boundary": None}
    ports, events = data.get("ports", []), data.get("events", [])
    edges = [{"source": event["port"], "target": event["instance"],
              "kind": event["role"], "detail": event["edge"]} for event in events]
    for port in ports:
        if port.get("role") == "data":
            edges.extend({"source": clock, "target": port["name"], "kind": "I/O clock association",
                          "detail": port.get("io_frontier")} for clock in port.get("io_clock_sources", []))
    issues = ([vars_issue(issue) for issue in reconcile_domains(domains, ports, events)]
              if intact and ports else [])
    return report("graph", "RTL structure and clock/reset review", data, [
        table("Authored clock domains (current Config)", domains),
        relations("Observed clock/reset and I/O associations", edges,
                  note="Associations from Slang boundary observations; not a full signal schematic."),
        table("Config versus observed boundary", issues,
              note="Empty does not imply closure if the graph is missing or stale."),
        table("Boundary ports", ports, ("name", "direction", "role", "datatype", "clock_sources",
              "reset_sources", "io_clock_complete", "io_frontier", "io_register_events",
              "io_feedthrough_inputs", "io_reference_kind", "io_clock_output_source")),
        table("Edge events", events), table("Unresolved edge events", data.get("unresolved_events", [])),
        table("Elaborated instances", [{"instance": name} for name in data.get("instances", [])]),
        tree("Symbolic boundary", data.get("boundary"))],
        context={"top": data.get("top"), "interface": data.get("interface")}, limitations=(
            "Graph observations cannot establish clock periods, generated clock ratios, I/O timing or timing exceptions.",
            "Only verified graph payloads are displayed; stale observations are historical and must be reviewed again."))


def vars_issue(issue) -> dict:
    """Expose the existing boundary issue fields without reimplementing reconciliation."""
    return {"code": issue.code, "signal": issue.signal, "detail": issue.detail}


def graph_review(workspace: Path, project: Path, interface: str) -> dict:
    """Read the Graph through its public API and current Config clock intent."""
    from flexsoc.api.design.rtl.graph.api import GraphAPI, GraphRequest
    from flexsoc.tasks.config.configuration import Configuration

    result = GraphAPI().execute(GraphRequest(action="show", run_dir=workspace,
                                             project_root=project, interface=interface))
    domains = Configuration(workspace).read().get("clock_domains", [])
    return graph_document(result.as_dict(), domains)


def sdc_review(workspace: Path, project: Path, interface: str) -> dict:
    """Read SDC structural checks and keep authored and execution Evidence separate."""
    from flexsoc.api.design.rtl.sdc.api import SdcAPI, SdcRequest

    data = SdcAPI().execute(SdcRequest(action="show", run_dir=workspace,
                                       project_root=project, interface=interface)).as_dict()
    if data["execution_integrity"] != "VERIFIED":
        data = {**data, "clocks": [], "issues": [], "checks": {}}
    return report("sdc", "SDC structural review", data, [
        table("Constraint clocks", data["clocks"]), table("Recorded issues", data["issues"]),
        tree("Structural checks", data["checks"])], context={"interface": interface},
        limitations=("Structural SDC review is not native STA. No constraints are generated or modified.",))


def lint_document(data: dict) -> dict:
    """Display recorded analyzer outcomes and diagnostic ownership without reclassification."""
    return report("lint", "RTL lint diagnostics", data, [
        table("Analyzer results", data.get("tools", []), chart=("tool", "total")),
        table("Diagnostic explorer", data.get("diagnostics", [])),
        table("Ownership matrix", data.get("owners", []))],
        context={"top": data.get("top"), **data.get("filters", {})}, limitations=(
            "Tool states and freshness are per analyzer. Recorded severity and priority are unchanged.",))


def lint_review(workspace: Path, project: Path, interface: str) -> dict:
    """Read all supported lint analyzers and owners; do not launch tools."""
    from flexsoc.api.dv.rtl.lint.api import LintAPI, LintRequest

    data = LintAPI().execute(LintRequest(project_root=project, workspace=workspace,
                                       action="show", interface=interface, tool="all")).as_dict()
    return lint_document(data)
