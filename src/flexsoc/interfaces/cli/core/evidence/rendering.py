"""Human-readable and JSON presentation for run Evidence."""

from __future__ import annotations

import json
from collections import Counter, defaultdict

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.evidence.evidence import EvidenceResult
from flexsoc.tasks.core.evidence.store import evidence_state


class EvidenceRenderer:
    """Render observed records without performing filesystem operations."""

    def render(self, result: EvidenceResult, view: str, as_json: bool) -> str:
        """Show the stage inventory or its full recorded file fingerprints."""
        entries = []
        for entry in result.entries:
            item = {"stage": entry.stage, "state": entry.state,
                    "freshness": entry.freshness, "integrity": entry.integrity,
                    "evidence_state": evidence_state(entry.freshness, entry.integrity, present=entry.state != "MISSING")}
            if entry.reason:
                item["reason"] = entry.reason
            if view == "show":
                item.update({"record": str(entry.record), "inputs": entry.inputs,
                             "outputs": entry.outputs, "changes": entry.changes})
            entries.append(item)
        if as_json:
            return json.dumps({"run_dir": str(result.run_dir), "stages": entries}, indent=2)
        if not entries:
            return "FlexSoC Evidence\n\nNo evidence records"
        if view == "summary":
            return self.summary(entries)
        text = render_table("FlexSoC Evidence", ("Stage", "Evidence"),
                            ((row["stage"], row["evidence_state"])
                             for row in entries))
        if view == "show":
            invalid = [(entry.stage, entry.reason) for entry in result.entries if entry.reason]
            if invalid:
                text += "\n\n" + render_table("Invalid records", ("Stage", "Reason"), invalid)
            files = []
            for entry in result.entries:
                for role, mapping in (("INPUT", entry.inputs), ("OUTPUT", entry.outputs)):
                    for name, digest in sorted(mapping.items()):
                        files.append((entry.stage, role, name, digest,
                                      "STALE" if name in entry.changes else "CLEAN"))
            if files:
                text += "\n\n" + render_table("Recorded files", ("Stage", "Role", "File", "SHA-256", "State"), files)
        return text

    @staticmethod
    def summary(entries: list[dict]) -> str:
        """Collapse clean branches, retaining every non-clean record by full path."""
        groups = defaultdict(list)
        order = ("INVALID", "STALE", "MISSING", "CLEAN")
        for row in entries:
            parts = row["stage"].split("/")
            depth = 4 if parts[:3] == ["dv", "rtl", "functional"] else 3
            groups["/".join(parts[:depth])].append(row)
        rows = []
        totals = Counter(row["evidence_state"] for row in entries)
        for group, records in sorted(groups.items()):
            counts = Counter(row["evidence_state"] for row in records)
            status = " · ".join(f"{counts[state]} {state}" for state in order if counts[state])
            rows.append((group, len(records), status))
            for record in records:
                if record["evidence_state"] != "CLEAN" and (len(records) > 1 or record["stage"] != group):
                    rows.append(("  └ " + record["stage"], 1, record["evidence_state"]))
        overall = " · ".join(f"{totals[state]} {state}" for state in order if totals[state])
        rows.append(("Total records", len(entries), overall))
        return render_table("FlexSoC Evidence", ("Stage group / record", "Records", "Evidence"), rows)
