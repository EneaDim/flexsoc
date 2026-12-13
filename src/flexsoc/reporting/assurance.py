"""Present recorded crossing reviews and formal proof observations."""
from pathlib import Path

from flexsoc.reporting.core import relations, report, table, tree
from flexsoc.tasks.dv.rtl.crossing.encoding import pack_document


def crossing_document(scope: str, data: dict) -> dict:
    """Keep structural findings, coverage, technical outcome and decisions distinct."""
    details = data.get("details", {}) if data.get("integrity") == "VERIFIED" else {}
    # Never expand shared source cones again in the offline HTML/JSON report.
    packed = pack_document({**data, "details": details})
    details = packed["details"]
    review = packed.get("review", {})
    checks = details.get("checks", [])
    findings = [{**finding, "rule": check["id"]} for check in checks
                for finding in check.get("findings", [])]
    crossings = [finding for finding in findings if finding.get("crossing_id")]
    edges = [{"source": " / ".join(map(str, f["source_domain"])),
              "target": " / ".join(map(str, f["destination_domain"])),
              "kind": scope.upper(), "detail": f["crossing_id"]} for f in crossings
             if f.get("source_domain") and f.get("destination_domain")]
    domains = details.get("clock_domains" if scope == "cdc" else "reset_domains", [])
    sections = [
        table("Observed domains", [{"signal": name, "edge": edge} for name, edge in domains]),
        relations("Domain crossing associations", edges, note="Each edge represents a recorded crossing ID."),
        table("Rule inventory", [{k: v for k, v in check.items() if k != "findings"}
                                 for check in checks], chart=("id", "finding_count")),
        table("Crossings", crossings, ("crossing_id", "assessment", "source", "destination",
              "source_domain", "destination_domain", "protection", "obligation_status")),
        table("Findings", findings, ("rule", "finding_id", "crossing_id", "status", "message",
              "source", "destination", "rtl_trace"),
              note="RTL trace is the shared reference index; inspect it in the trace explorer."),
        tree("Engineering review closure", review),
        table("Review targets", review.get("targets", [])),
        tree("Analysis coverage and obligations", {key: details.get(key) for key in (
            "limitations", "assessment_counts", "protection_counts", "obligation_counts",
            "synchronous_reset_domains")})]
    if "references" in packed:
        sections.append({"kind": "crossing-traces", "title": "RTL trace explorer",
                         "note": "Enter the RTL trace index from a finding or review target. Only that trace is expanded."})
    return report(scope, f"{scope.upper()} structural review", packed, sections,
        context={"top": data.get("top"), "interface": data.get("interface")}, limitations=(
            "Structural screening covers observed paths only; reviewed acceptance is not automatic proof.",
            "The report does not accept or revoke decisions. Source references are recorded locations."))


def crossing_review(scope: str, workspace: Path, project: Path, interface: str) -> dict:
    """Read exactly one CDC or RDC public Result without running structural analysis."""
    from flexsoc.api.dv.rtl.cdc.api import CdcAPI, CdcRequest
    from flexsoc.api.dv.rtl.rdc.api import RdcAPI, RdcRequest

    api, request = {"cdc": (CdcAPI, CdcRequest), "rdc": (RdcAPI, RdcRequest)}[scope]
    data = api().execute(request(action="show", run_dir=workspace,
                                 project_root=project, interface=interface)).as_dict()
    return crossing_document(scope, data)


def formal_document(data: dict, interface: str) -> dict:
    """Show actual proof modes, targets, properties and recorded witness references."""
    records = data.get("records", [])
    properties = [{**prop, "interface": row["interface"], "target": row["target"],
                   "mode": row["mode"], "evidence": row.get("evidence")}
                  for row in records if row.get("evidence") in {"CLEAN", "STALE"}
                  for prop in row.get("properties", [])]
    return report("formal", "Formal verification", data, [
        table("Recorded property counts", [{"status": key, "count": val}
              for key, val in data.get("counts", {}).items()], chart=("status", "count")),
        table("Proof targets and eligibility", data.get("targets", [])),
        table("Proof attempts", [{k: v for k, v in row.items() if k != "properties"} for row in records],
              ("interface", "target", "mode", "engine", "native_status", "evidence", "complete",
               "requested_depth", "bounded_steps", "timeout_s", "diagnostic", "toolchain_status")),
        table("Properties and witnesses", properties, ("interface", "target", "mode", "hierarchy",
              "status", "evidence", "vacuity_status", "trace", "vacuity_witness")),
        tree("Property and tool details", records)], context={"interface": interface}, limitations=(
            "BMC, proof and cover have different semantics; bounded PASS is not an unbounded proof.",
            "Counterexamples and witnesses are recorded artifact references, not reconstructed waveforms.",
            "Formal eligibility and qualification are distinct; stale attempts are historical."))


def formal_review(workspace: Path, project: Path, interface: str) -> dict:
    """Inspect all authored CSR and IP proof scopes without starting a solver."""
    from flexsoc.api.dv.rtl.formal.api import FormalAPI, FormalRequest

    data = FormalAPI().execute(FormalRequest(project_root=project, workspace=workspace,
                                             action="show", interface=interface, scope="all")).as_dict()
    return formal_document(data, interface)
