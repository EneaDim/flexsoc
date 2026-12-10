"""Read-only rendering for Model Tests and their native outcomes."""
from __future__ import annotations

import json
import hashlib
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.dv.model.tests import ModelTestsResult


class ModelTestsRenderer:
    """Present technical Model Tests outcomes independently of Evidence state."""

    def render(self, result: ModelTestsResult, view: str, as_json: bool) -> str:
        """Render the summary or individual cases without invoking runners."""
        data = {"status": result.status, "changed": result.changed,
                "run_dir": str(result.run_dir), "summary": str(result.summary),
                "cases": result.cases, "case_reasons": result.case_reasons,
                "runners": result.runners, "freshness": result.freshness,
                "integrity": result.integrity, "evidence": str(result.evidence_path),
                "changes": result.changes, "detail": result.detail,
                "acceptance_freshness": result.acceptance_freshness,
                "acceptance_integrity": result.acceptance_integrity,
                "acceptance": str(result.acceptance_path) if result.acceptance_path else None,
                "execution_status": result.execution_status,
                "sources": [str(path) for path in result.sources],
                "model_sources": [str(path) for path in result.model_sources]}
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if result.html_report is not None:
            data.update(html_report=str(result.html_report), execution_status=result.execution_status)
            if not as_json:
                return render_table("Model Verification Explorer", ("Field", "Value"), (
                    ("Report", result.status), ("Execution result", result.execution_status),
                    ("Freshness", result.freshness), ("Integrity", result.integrity),
                    ("HTML", str(result.html_report))))
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        def display_path(path):
            """Use workspace-relative paths in terminal output only."""
            return str(path.relative_to(result.run_dir) if path.is_relative_to(result.run_dir) else path)

        counts = {state: sum(value == state for value in result.cases.values())
                  for state in ("PASS", "FAILED", "NOT_RUN")}
        output = render_table("Model Tests", ("Field", "Value"), (
            ("Result", result.status),
            ("Test sources", len(result.sources)),
            ("Model sources", len(result.model_sources)),
            ("PASS", counts["PASS"]),
            ("FAILED", counts["FAILED"]), ("NOT_RUN", counts["NOT_RUN"]),
            ("Evidence", evidence_state(result.freshness, result.integrity)),
            ("Acceptance", evidence_state(result.acceptance_freshness, result.acceptance_integrity)),
            ("Last execution", result.execution_status or "NOT_RUN"),
            ("Detail", result.detail or "—")))
        if view == "show":
            output += "\n" + render_table("Authored sources", ("Kind", "Path"),
                [(kind, display_path(path)) for kind, paths in (("Test", result.sources), ("Model", result.model_sources))
                 for path in paths])
            output += "\n" + render_table("Test cases", ("Case", "Status", "Reason"),
                         ((self.case_label(name), state, result.case_reasons.get(name, "—"))
                          for name, state in sorted(result.cases.items())))
            output += "\nSummary: " + str(result.summary)
        return output

    def case_label(self, name: str) -> str:
        """Keep display names short, printable and uniquely identifiable."""
        safe = name.encode("unicode_escape").decode("ascii")
        if len(safe) <= 100:
            return safe
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
        return f"{safe[:72]}... [{digest}]"
