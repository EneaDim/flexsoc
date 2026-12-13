"""Render authored and functional RTL Results without executing a Task."""
from __future__ import annotations

import json
from flexsoc.interfaces.cli.output import render_table, format_bytes
from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsResult


class RTLTestsRenderer:
    """Present a functional Result consistently in Rich, plain text or JSON."""

    def render(self, result: RTLTestsResult, as_json: bool, *, plain: bool = False) -> str:
        """Render stored fields only, including native simulation diagnostics."""
        if as_json:
            return json.dumps(result.as_dict(), indent=2, sort_keys=True)
        if result.interface_contract is not None:
            contract = result.interface_contract
            output = f"Verification interface config: {contract['config']}\n"
            if not contract["interfaces"]:
                return output + "No logical stream interfaces configured."
            tables = []
            for name, item in contract["interfaces"].items():
                rows = [("Direction (DUT)", item["direction"]), ("Protocol", item["protocol"]),
                        ("Clock", item["clock"]), ("Valid", item["valid"]),
                        ("Ready", item.get("ready") or "—"),
                        ("Field -> HDL", "\n".join(f"{key} -> {pin}" for key, pin in item["fields"].items())),
                        ("Example record", repr(item["record_example"]))]
                tables.append(render_table(name, ("Field", "Value"), rows, color=False if plain else None))
            return output + "\n".join(tables) + "\nExample values are placeholders, not predictions."
        rows = [("Result", result.status), ("Top", result.top), ("Interface", result.interface),
                ("Scenario", result.test or "all"), ("Evidence", result.evidence_state),
                ("Freshness", result.freshness), ("Integrity", result.integrity)]
        if result.action == "export-c":
            rows.append(("Scope", result.reason))
            rows.extend(("Generated C", path) for path in result.outputs)
        if result.log:
            rows.extend([("Exit code", result.exit_code), ("Reason", result.reason),
                         ("Log", result.log), ("Results XML", result.report), ("Waveform", result.wave),
                         ("Inputs applied", result.inputs_applied), ("Checks executed", result.checks_executed),
                         ("Checks failed", result.checks_failed), ("Transactions", result.transactions_completed)])
        if result.html_report:
            rows.append(("HTML report", result.html_report))
        if result.metrics and result.action == "show":
            m = result.metrics
            for key, label in (("inputs", "Planned input transactions"), ("requested", "Requested transactions"),
                               ("accepted", "Accepted transactions"), ("expected", "Expected transactions"),
                               ("actual", "Observed transactions")):
                if key in m.get("vectors", {}):
                    rows.append((label, sum(m["vectors"][key].values())))
            for key, label in (("passed_checks", "Passed checks"), ("failed_checks", "Failed checks"),
                               ("unexpected_transactions", "Unexpected transfers"), ("pending_transactions", "Pending expectations")):
                if key in m.get("scoreboard", {}):
                    rows.append((label, m["scoreboard"][key]))
            rows.extend([("Simulator", m.get("simulator")), ("Seed", m.get("seed")),
                         ("Coverage instrumented", m.get("coverage")),
                         ("Simulation time", f'{m["simulation_time_ps"] / 1000:g} ns' if "simulation_time_ps" in m else None),
                         ("Execution time", f'{m["execution_seconds"]:.3f} s' if "execution_seconds" in m else None),
                         ("Results size", format_bytes(m.get("results_bytes"))),
                         ("Build cache size", format_bytes(m.get("build_bytes")))])
        if result.viewer:
            rows.extend([("Viewer", result.viewer), ("Viewer status", result.viewer_status),
                         ("Viewer PID", result.viewer_pid), ("Viewer log", result.viewer_log)])
        if result.viewer_details:
            d = result.viewer_details
            rows.extend([("Viewer waveform", d["waveform"]), ("Viewer format", d["format"]),
                         ("Display backend", d.get("display_backend", "Not launched")), ("Layout", d["layout"]),
                         ("Wave view", d["view"]), ("Selected signals", d["selected_signals"]),
                         ("Dump scopes / variables", f'{d["scopes"]} / {d["variables"]}'),
                         ("Observed value changes", d["value_changes"]), ("Conversion cache hit", d["cache_hit"]),
                         ("Conversion time", f'{d["conversion_seconds"]:.3f} s'),
                         ("Preparation time", f'{d["preparation_seconds"]:.3f} s'),
                         ("Original FST size", format_bytes(d["fst_bytes"])),
                         ("Derived VCD size", format_bytes(d["vcd_bytes"]))])
            if d.get("layout_source"):
                rows.append(("Authored layout source", d["layout_source"]))
            if d["missing_signals"]:
                rows.append(("Not present in dump", "\n".join(d["missing_signals"])))
        # Plain and Rich use the same information selection.
        color = False if plain else None
        output = render_table("RTL Tests", ("Field", "Value"), rows, color=color)
        if result.scenarios and result.action == "show":
            output += "\n" + render_table("Authored scenarios", ("Scenario", "Evidence"), sorted(result.scenarios.items()))
        if result.summary and result.action in {"summary", "show"}:
            output += "\n" + render_table("Simulation matrix", ("Interface", "Backend", "TB", "Scenarios", "Ready", "PASS", "FAIL", "TIMEOUT", "NOT_RUN", "CORRUPT"), result.summary)
        if result.execution_evidence and result.action == "show":
            output += "\n" + render_table("Execution Evidence", ("Interface / scenario", "Evidence"), sorted(result.execution_evidence.items()))
        if result.action == "show" and result.scenario_matrix:
            output += "\n" + render_table("Scenario results", ("Interface", "Backend", "Test", "Source", "Simulation", "Reason"), result.scenario_matrix)
        if result.diagnostic:
            output += "\nSimulator diagnostics:\n" + "\n".join(result.diagnostic)
        return output
