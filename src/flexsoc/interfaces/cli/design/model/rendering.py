"""Read-only rendering for the authored Model stage."""
from __future__ import annotations

import json
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.design.model.model import ModelResult


class ModelRenderer:
    """Present Model Results without modifying source or Evidence."""

    def render(self, result: ModelResult, view: str, as_json: bool) -> str:
        """Render one compact or detailed view of existing model data."""
        data = {"status": result.status, "changed": result.changed, "run_dir": str(result.run_dir),
                "files": [str(path) for path in result.files], "freshness": result.freshness,
                "integrity": result.integrity, "evidence": str(result.evidence_path),
                "changes": result.changes, "detail": result.detail}
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        rows = (("Result", result.status), ("Detail", result.detail or "—"), ("Evidence", evidence_state(result.freshness, result.integrity)), ("Sources", len(result.files)),
                 )
        output = render_table("Reference model", ("Field", "Value"), rows)
        if view == "show":
            output += "\n" + render_table("Authored sources", ("Path",), ((str(p),) for p in result.files))
            output += "\nEvidence: " + str(result.evidence_path)
        return output
