"""Format Config results for human and machine-readable views."""

import json

from flexsoc.interfaces.cli.output import render_table, short_path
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
        rows = [("Evidence", data["evidence_state"]), ("Run", result.run_dir),
                ("Name", result.values["name"]), ("Version", result.values["version"]),
                ("Kind", result.values["kind"])]
        sections = [render_table("FlexSoC Config", ("Field", "Value"), rows)]
        if view == "show":
            sections.extend(config_sections(result.saved_values))
            sections.append(render_table("Evidence", ("Field", "Value"), (
                ("Settings", short_path(result.path, result.run_dir)), ("SHA-256", result.sha256),
                ("Accepted SHA-256", result.accepted_sha256 or "—"))))
        return sections[0].rstrip("\n") + "".join("\n\n" + section.strip("\n")
                                                   for section in sections[1:])


def config_sections(values: dict) -> list[str]:
    """Render authored hardware intent without inferring absent clocks or resets."""
    sections = []
    domains = values.get("clock_domains", [])
    if domains:
        sections.append(render_table("Clock domains", ("Domain", "Clock", "Period (ns)", "Frequency (MHz)"),
            ((d["name"], d["clock"], d.get("period_ns"),
              f"{1000 / d['period_ns']:.6g}" if d.get("period_ns") else None) for d in domains)))
        resets = [(d["name"], d["reset"], d["reset_polarity"]) for d in domains if d.get("reset")]
        if resets:
            sections.append(render_table("Reset domains", ("Domain", "Reset", "Polarity"), resets))
    if values.get("csr_banks"):
        sections.append(render_table("CSR banks", ("Bank", "Block", "Domain", "Reg2hw", "Hw2reg", "Prefix"),
            ((name, b["block"], b["domain"], b["reg2hw"], b["hw2reg"], b["prefix"] or "—")
             for name, b in values["csr_banks"].items())))
    if values.get("functional_ports"):
        sections.append(render_table("Functional ports", ("Port", "Direction", "Bits", "Signed"),
            ((name, p["direction"], p["width"], "yes" if p.get("signed") else "no")
             for name, p in values["functional_ports"].items())))
    if values.get("verification_interfaces"):
        sections.append(render_table("Verification interfaces", ("Interface", "Direction", "Clock", "Valid", "Ready", "Period (ns)"),
            ((name, b["direction"], b["clock"], b["valid"], b.get("ready"), b.get("period_ns"))
             for name, b in values["verification_interfaces"].items())))
        sections.append(render_table("Payload bindings", ("Interface", "Field", "Port"),
            ((name, field, pin) for name, b in values["verification_interfaces"].items()
             for field, pin in b["fields"].items())))
    if values.get("clock_relationships"):
        sections.append(render_table("Clock relationships", ("Clock A", "Clock B", "Relation"),
            ((*r["clocks"], r["relation"]) for r in values["clock_relationships"])))
    if values.get("reset_groups"):
        sections.append(render_table("Reset groups", ("Group", "Resets"),
            ((i, ", ".join(group)) for i, group in enumerate(values["reset_groups"], 1))))
    for key, title, columns in (("input_clock_domains", "Input launch clocks", ("Port", "Clock")),
                                ("sdc_defaults", "SDC defaults", ("Constraint", "Value")),
                                ("rtl_core", "RTL core", ("Field", "Value"))):
        if values.get(key):
            sections.append(render_table(title, columns, values[key].items()))
    return sections
