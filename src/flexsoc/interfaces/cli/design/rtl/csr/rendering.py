"""Render current CSR sources, outputs and Evidence without file writes."""
from __future__ import annotations

import json

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.design.rtl.csr.csr import CSRResult


class CSRRenderer:
    """Present authored and generated CSR artifact status."""

    def render(self, result: CSRResult, view: str, as_json: bool) -> str:
        """Display a stable table or the corresponding structured JSON."""
        data = {"status": result.status, "action": result.action, "run_dir": str(result.run_dir),
                "sources": [str(p) for p in result.sources], "outputs": [str(p) for p in result.outputs],
                "freshness": result.freshness, "integrity": result.integrity, "evidence": str(result.evidence), "generations": result.generations, "diagnostics": list(result.diagnostics)}
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        rows = (("Status", result.status), ("Evidence", evidence_state(result.freshness, result.integrity)), ("HJSON sources", len(result.sources)),
                ("Generated files", len(result.outputs)))
        output = render_table("CSR", ("Field", "Value"), rows)
        if result.diagnostics:
            output += "\n" + render_table("Diagnostics", ("Message",), ((msg,) for msg in result.diagnostics))
        if view == "show":
            output += "\n" + render_table("RegGen producers", ("Action", "Evidence"),
                        ((action, evidence_state(state["freshness"], state["integrity"], present=state["record"] != "MISSING"))
                         for action, state in result.generations.items()))
            output += "\n" + render_table("HJSON sources", ("Path",), ((str(p),) for p in result.sources))
            if result.outputs:
                output += "\n" + render_table("Generated artifacts", ("Path",), ((str(p),) for p in result.outputs))
            output += "\nEvidence: " + str(result.evidence)
        return output
