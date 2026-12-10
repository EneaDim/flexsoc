"""Render Doctor observations without probing tools or reading files."""

import json
from dataclasses import asdict

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.doctor.doctor import DoctorResult


class DoctorRenderer:
    """Present toolchain observations as summary, table, or JSON."""

    def render(self, result: DoctorResult, view: str, as_json: bool) -> str:
        """Format the existing result without changing its status."""
        counts = {state: sum(t.status == state for t in result.tools)
                  for state in ("OK", "MISMATCH", "MISSING", "UNKNOWN")}
        if as_json:
            data = {"lock": str(result.lock_path), "ok": result.ok,
                    "counts": counts, "tools": [asdict(t) for t in result.tools]}
            return json.dumps(data if view == "show" else
                              {"lock": data["lock"], "ok": data["ok"], "counts": counts}, indent=2)
        summary = render_table("FlexSoC Doctor", ("Status", "Count"), counts.items())
        if view == "summary":
            return summary
        detail = render_table("Toolchain", ("Tool", "Expected", "Found", "Status"),
                              ((t.name, t.expected, t.found, t.status) for t in result.tools))
        locations = render_table("Executable locations", ("Tool", "PATH match", "Resolved target"),
                                 ((t.name, t.executable or "—", t.resolved or "—")
                                  for t in result.tools))
        return f"{summary}\n\n{detail}\n\n{locations}\n\nLock: {result.lock_path}"
