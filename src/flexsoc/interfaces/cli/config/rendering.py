"""Format Config results for human and machine-readable views."""

import json

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.store import evidence_state
from flexsoc.tasks.config.config import ConfigResult


class ConfigRenderer:
    """Render existing Config and Evidence state without side effects."""

    def render(self, result: ConfigResult, view: str, as_json: bool) -> str:
        """Present existing result fields without recomputing Evidence."""
        if result.runtime is not None:
            return (json.dumps(result.runtime, indent=2, sort_keys=True) if as_json else render_table(
                "FlexSoC CLI Settings", ("Scope", "Option", "Value"),
                [(scope, name, value) for scope, options in sorted(result.runtime.items())
                 for name, value in sorted(options.items())]))
        data = {
            "status": result.status, "changed": result.changed,
            "run_dir": str(result.run_dir), "config_file": str(result.path),
            "values": result.values, "saved_values": result.saved_values,
            "freshness": result.freshness, "integrity": result.integrity,
            "sha256": result.sha256, "accepted_sha256": result.accepted_sha256,
        }
        data["evidence_state"] = evidence_state(result.freshness, result.integrity)
        if as_json:
            return json.dumps(data, indent=2, sort_keys=True)
        rows = [("Evidence", evidence_state(result.freshness, result.integrity)), ("Run", result.run_dir),
                ("Name", result.values["name"]), ("Version", result.values["version"]),
                ("Kind", result.values["kind"])]
        if view == "show":
            rows.extend((key, json.dumps(value) if isinstance(value, (dict, list)) else value)
                        for key, value in sorted(result.saved_values.items()))
            rows.extend((("Settings", result.path), ("SHA-256", result.sha256),
                         ("Accepted SHA-256", result.accepted_sha256 or "—")))
        return render_table("FlexSoC Config", ("Field", "Value"), rows)
