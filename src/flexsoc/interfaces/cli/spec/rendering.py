"""Present Spec operation results without performing stage work."""

import json

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.spec.spec import SpecResult


class SpecRenderer:
    """Format read-only Spec summaries, detailed paths, and JSON."""

    def render(self, result: SpecResult, view: str, as_json: bool) -> str:
        """Render existing technical values without touching the workspace."""
        data = {
            "status": result.status, "changed": result.changed,
            "run_dir": str(result.run_dir), "files": [str(path) for path in result.files],
            "freshness": result.freshness, "integrity": result.integrity,
            "evidence_path": str(result.evidence_path),
            "requirements": result.requirements, "testpoints": result.testpoints,
            "issues": list(result.issues), "errors": list(result.errors),
        }
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        rows = [("Status", result.status), ("Evidence", evidence_state(result.freshness, result.integrity)), ("Documents", len(result.files)),
                ("Requirements", len(result.requirements)), ("Testpoints", len(result.testpoints)),
                ("Run", result.run_dir)]
        content = render_table("FlexSoC Spec", ("Field", "Value"), rows)
        if view == "show":
            content += "\n\n" + render_table("Authored sources", ("Document", "Path"),
                                                   [(path.relative_to(result.run_dir / "spec"), path) for path in result.files])
            if result.requirements:
                content += "\n\n" + render_table("Requirements", ("ID", "TDS", "Statement"),
                    [(name, ", ".join(item["spec_refs"]), item.get("statement", "—"))
                     for name, item in result.requirements.items()])
            if result.testpoints:
                content += "\n\n" + render_table("Testplan", ("ID", "Requirements", "Level", "Description"),
                    [(name, ", ".join(item["requirements"]), item.get("qualification_level") or "—",
                      item.get("description", "—")) for name, item in result.testpoints.items()])
            content += f"\n\nEvidence: {result.evidence_path}"
        if result.issues and (view == "show" or result.status not in {"CREATED", "PRESERVED"}):
            content += "\n\n" + render_table("Diagnostics", ("Issue",), [(issue,) for issue in result.issues])
        elif result.issues:
            content += f"\nAuthored scaffold: {len(result.issues)} open diagnostics; inspect with fx spec --show."
        return content
