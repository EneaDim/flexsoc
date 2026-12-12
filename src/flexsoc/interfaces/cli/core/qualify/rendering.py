"""Render scoped qualification decisions without changing them."""
from __future__ import annotations
import json
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.qualify.qualify import QualifyResult


class QualifyRenderer:
    """Show qualification gate outcomes and limitations."""

    def render(self, result: QualifyResult, view: str, as_json: bool) -> str:
        """Return one text table or stable JSON qualification report."""
        data = {"status": result.status, "level": result.level, "report": str(result.report),
                "interfaces": list(result.interfaces), "checks": result.checks, "issues": list(result.issues)}
        if result.workload is not None:
            data["workload"] = result.workload
        if as_json:
            return json.dumps(data, indent=2)
        lines = [("Qualification", result.status), ("Level", result.level),
                 ("Interfaces", ", ".join(result.interfaces)),
                 ("Out of scope", ", ".join(bus for bus in ("reg_iface", "tlul", "axi_lite") if bus not in result.interfaces) or "None"),
                 ("Attestation", str(result.report))]
        if result.workload is not None:
            lines.append(("Workload", result.workload))
        tables = [render_table("FlexSoC Qualification", ("Field", "Value"), lines)]
        if view == "show" or result.status != "QUALIFIED" or result.level in ("L3", "L4"):
            rows = []
            for label, outcome in result.checks.items():
                scope, _, gate = label.partition(" / ")
                state, _, detail = outcome.partition(" (")
                rows.append((scope if gate else "Common", gate or label, state,
                             detail.removesuffix(")") if detail else "—"))
            tables.append(render_table("QUALIFICATION GATES", ("Scope", "Gate", "Result", "Details"), rows))
            if result.issues:
                tables.append(render_table("BLOCKING ISSUES", ("#", "Reason"), enumerate(result.issues, 1)))
        return "\n".join(tables)
