"""Read-only presentation of authored RTL core snapshots."""
from __future__ import annotations

import json

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.design.rtl.ip.ip import RTLResult


class RTLRenderer:
    """Present core files and Evidence without modifying the run."""

    def render(self, result: RTLResult, view: str, as_json: bool) -> str:
        """Render a compact table, detailed paths or structured JSON."""
        data = {"status": result.status, "changed": result.changed,
                "run_dir": str(result.run_dir), "files": [str(p) for p in result.files],
                "freshness": result.freshness, "integrity": result.integrity,
                "evidence": str(result.evidence_path), "changes": result.changes, "interface": result.variant,
                "generated": [str(p) for p in result.generated],
                "producer_freshness": result.producer_freshness, "variants": result.variants,
                "core_file": str(result.core_file) if result.core_file else None,
                "core_module": result.core_module, "diagnostics": list(result.diagnostics)}
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        fields = [("Status", result.status), ("Evidence", evidence_state(result.freshness, result.integrity)), ("Sources", len(result.files)),
                  ("Source paths", "\n".join(str(p.relative_to(result.run_dir)) if p.is_relative_to(result.run_dir) else str(p) for p in result.files) or "—"),
                  ]
        if result.core_file:
            fields.extend((("Core module", result.core_module),
                           ("Core file", result.core_file.relative_to(result.run_dir))))
        if result.variant:
            fields.extend((("Interface", result.variant), ("Generated", len(result.generated)),
                           ("Producer Evidence", evidence_state(result.producer_freshness, result.variants[result.variant]["integrity"],
                                                               present=result.variants[result.variant]["record"] != "MISSING"))))
        result_text = render_table("RTL core", ("Field", "Value"), fields)
        if result.diagnostics:
            result_text += "\n" + render_table("Diagnostics", ("Message",), ((msg,) for msg in result.diagnostics))
        if view == "show":
            if result.variants:
                result_text += "\n" + render_table("RTL interface variants",
                    ("Interface", "Evidence"),
                    ((name, evidence_state(state["freshness"], state["integrity"], present=state["record"] != "MISSING"))
                     for name, state in result.variants.items()))
            if result.files:
                result_text += "\n" + render_table("Authored sources", ("Path",),
                                                    ((str(p),) for p in result.files))
            result_text += "\nEvidence: " + str(result.evidence_path)
        return result_text
