"""Read-only presentation of persisted Trace reports."""
from __future__ import annotations

import json
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.core.trace.trace import TraceResult


class TraceRenderer:
    """Present actual functional coverage without awarding qualification."""

    def render(self, result: TraceResult, view: str, as_json: bool) -> str:
        """Render summary or requirement detail from a saved report."""
        rows = list(result.rows)
        current = (result.freshness, result.integrity) == ("CLEAN", "VERIFIED")
        covered = sum(1 for row in rows if row["model_cases"] and
                      all(value == "PASS" for value in row["model_cases"].values())) if current else 0
        data = {"status": result.status, "report": str(result.report),
                "freshness": result.freshness, "integrity": result.integrity,
                "testplan_items": len(rows), "model_covered": covered,
                "unmapped": list(result.unmapped), "issues": list(result.issues)}
        data["level"] = result.level
        if result.level == "L2":
            required = [row for row in rows if
                        (row["level"] == "L2" and (row["rtl_results"] or not row.get("qualification_gates"))) or
                        (row["level"] == "L1" and row["rtl_results"])]
            data["qualification_allocations"] = {row["testplan"]: {
                "gates": row["qualification_gates"], "status": row["qualification_status"]}
                for row in rows if row.get("qualification_gates")}
            data.update(interface=result.interface, scenarios=result.scenarios, issues=list(result.issues),
                        rtl_required=len(required),
                        rtl_covered=sum(bool(row["rtl_results"]) and all(s == "PASS" for s in row["rtl_results"].values())
                                        for row in required) if current else 0)
        if view == "show":
            data["rows"] = rows
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        unmapped = str(len(result.unmapped))
        if result.unmapped and view == "show":
            unmapped += "\n" + "\n".join(str(item) for item in result.unmapped)
        output = render_table(f"FlexSoC Trace — {result.level}", ("Field", "Value"), (
            ("Report", result.report), ("Testplan items", len(rows)),
            ("Current model covered", f"{covered} / {len(rows)}"), ("Unmapped", unmapped),
            ("Evidence", data["evidence_state"])))
        if result.level == "L2":
            if view == "show":
                output += "\n\n" + render_table("RTL execution", ("Scenario", "Result"), result.scenarios.items())
            output += "\n" + f"Interface: {result.interface}; Current required RTL allocations covered: {data['rtl_covered']} / {data['rtl_required']}"
            if view == "show" and data["qualification_allocations"]:
                output += "\n\n" + render_table("Qualification allocations (not evaluated by Trace)",
                    ("Testplan", "Gates", "Status"),
                    ((name, ", ".join(item["gates"]), item["status"])
                     for name, item in data["qualification_allocations"].items()))
        if result.issues:
            output += "\n" + "\n".join(result.issues)
        if view == "show":
            output += "\n\n" + render_table("Requirement links", ("CDS", "TDS", "Requirements", "Testplan", "Level", "Model cases", "RTL tests"),
                       (("\n".join(row["cds"]), "\n".join(row["tds"]), "\n".join(row["requirements"]),
                         row["testplan"], str(row["level"] or "UNALLOCATED"),
                         "\n".join(f"{name}={state}" for name, state in row["model_cases"].items()),
                         "\n".join(f"{name}={state}" for name, state in row["rtl_results"].items())
                         if result.level == "L2" else "\n".join(row["rtl_tests"])) for row in rows))
        return output
