"""Compact human views for independent structural screening results."""
from collections import Counter, defaultdict
from pathlib import Path
from textwrap import fill

import click

from flexsoc.interfaces.cli.output import render_table


def _describe(value: object) -> str:
    """Render structured observations as readable text, not raw JSON."""
    if isinstance(value, dict):
        if "name" in value:
            name = value["name"]
            location = Path(value.get("file") or "").name
            return f"{name} ({location}:{value.get('line', 0)})" if location else name
        return "; ".join(f"{key}: {_describe(item)}" for key, item in value.items())
    if isinstance(value, (tuple, list)):
        return ", ".join(_describe(item) for item in value) or "—"
    return str(value) if value is not None else "—"


def _trace_lines(item: dict, detailed: bool) -> list[str]:
    """Present original source locations with explicit truncation in previews."""
    trace = item.get("rtl_trace")
    if not trace:
        return []
    lines = []
    if trace.get("path"):
        lines.append("Observed dependency: " + " -> ".join(trace["path"]))
    lines.extend("Direct receiving stage: " + " -> ".join(path) for path in trace.get("protection_paths", ()))
    refs = trace.get("locations", [])
    # Prefer the exact statements and process body to declaration-only sites.
    priorities = {"register_assignment": 0, "combinational_assignment": 1, "port_binding": 2, "process_body": 3}
    ordered = sorted(refs, key=lambda ref: (priorities.get(ref["role"], 4), ref["file"], ref["line"], ref["signal"]))
    if detailed:
        grouped = defaultdict(lambda: defaultdict(set))
        for ref in ordered:
            grouped[ref["file"]][(ref["line"], ref.get("end_line"), ref["role"])].add(ref["signal"])
        for file, entries in grouped.items():
            lines.append(f"RTL {file}")
            for (line, end, role), signals in sorted(entries.items(), key=lambda entry: (entry[0][0], entry[0][1] or 0, entry[0][2])):
                span = f"{line}" + (f"-{end}" if end and end != line else "")
                lines.append(f"  {span} [{role}] " + ", ".join(sorted(signals)))
    else:
        for ref in ordered[:3]:
            end = ref.get("end_line")
            span = f":{ref['line']}" + (f"-{end}" if end and end != ref["line"] else "")
            lines.append(f"RTL {Path(ref['file']).name}{span} [{ref['role']}] {ref['signal']}")
    if len(refs) > 3 and not detailed:
        lines.append(f"{len(refs) - 3} more RTL references in selected detail/report")
    if trace.get("unlocated_signals"):
        missing = trace["unlocated_signals"]
        lines.append("Source positions unavailable: " + (", ".join(missing) if detailed else f"{len(missing)} signal(s)"))
    if trace.get("configuration_reference"):
        lines.append("Configuration: " + trace["configuration_reference"])
    if detailed or not refs:
        lines.append(trace["note"])
    return lines


def _rtl_columns(item: dict) -> tuple[str, str, str]:
    """Return compact endpoint ranges and associated locations without inventing positions."""
    trace = item.get("rtl_trace", {})
    refs = trace.get("locations", [])

    def spans(locations):
        """Keep the original file basename and range; full paths remain in detail."""
        values = list(dict.fromkeys(f"{Path(ref['file']).name}:{ref['line']}" +
                    (f"-{ref['end_line']}" if ref.get("end_line") and ref["end_line"] != ref["line"] else "")
                    for ref in locations if ref.get("file") and ref.get("line", 0) > 0))
        return "\n".join(values[:2] + ([f"+{len(values)-2} more"] if len(values) > 2 else [])) or "—"

    def endpoint(key):
        """Prefer the assignments to the exact endpoint over its enclosing process."""
        value = item.get(key, {})
        if not isinstance(value, dict):
            return "—"
        matches = [ref for ref in refs if ref["signal"] == value.get("name")]
        assigned = [ref for ref in matches if ref["role"] == "register_assignment"]
        return spans(assigned or matches or [value])

    relevant = [ref for ref in refs if ref["role"] in {"register_assignment", "combinational_assignment", "port_binding"}]
    return endpoint("source"), endpoint("destination"), (spans(relevant or refs) if refs else trace.get("configuration_reference", "—"))


def _review_rows(review: dict, target: str | None = None, dimension: str = "all") -> list[dict]:
    """Select only the requested engineering decisions, without changing their scope."""
    return [row for row in review.get("targets", ())
            if (not target or target == "all" or target in {row["id"], row["check"], row.get("finding_id"), row["key"]})
            and (dimension == "all" or dimension == row["dimension"])]


def _render_review(data: dict, target: str | None, dimension: str, decision: bool) -> None:
    """Render the closure matrix, exact decision targets and audit metadata."""
    review = data.get("review", {})
    if not review:
        return
    counts = review["counts"]
    click.echo(render_table("Engineering review closure", ("Dimension", "Result", "Basis", "Open", "Accepted", "Blocked"),
        ((name.capitalize(), "PASS" if state == "PASS_REVIEWED" else state,
          "REVIEWED" if state == "PASS_REVIEWED" else "AUTOMATIC / N/A" if state == "PASS" else "—",
          counts[name]["OPEN"], counts[name]["PASS_REVIEWED"], counts[name]["FAIL"])
         for name, state in review["dimensions"].items())))
    click.echo(f"Closure: {review['status']}  |  Review evidence: {review['ledger_state']}  |  History events: {len(review['history'])}")
    click.echo("PASS_REVIEWED = engineering acceptance, not automatic proof or complete technical coverage.")
    if not (decision or target):
        return
    if decision and review["history"]:
        event = review["history"][-1]
        click.echo(render_table("Recorded decision", ("Field", "Value"), (
            ("Decision", event["decision"].upper()), ("Targets", len(event["targets"])),
            ("Reviewer", event["reviewer"]), ("Reason", fill(event["reason"], 65)),
            ("Reference", fill(event["reference"], 65)), ("UTC", event["timestamp"]))))
    rows = _review_rows(review, target, dimension)
    if decision and target == "all":
        click.echo("Bulk decision recorded. Use --show or --debug ID to inspect individual targets.")
        rows = []
    if target and any(row["check"] == target for row in rows) and len(rows) > 10:
        click.echo(f"Showing 10 of {len(rows)} review targets; inspect a finding ID or use --json for all.")
        rows = rows[:10]
    if rows:
        click.echo(render_table("Review targets", ("Target", "Dimension", "Result", "Basis", "RTL references", "Property / reason"),
            ((row.get("finding_id", row["id"]), row["dimension"], "PASS" if row["status"] == "PASS_REVIEWED" else row["status"],
              "REVIEWED" if row["status"] == "PASS_REVIEWED" else "—", _rtl_columns(row)[2],
              fill(row["description"], 55)) for row in rows)))
        if target and target != "all":
            for row in rows:
                if row.get("decision"):
                    accepted = row["decision"]
                    click.echo(f"{row['key']} accepted by {accepted['reviewer']} at {accepted['timestamp']}")
                    click.echo("Reason: " + accepted["reason"] + " | Reference: " + accepted["reference"])
                for line in _trace_lines(row, True):
                    click.echo(line)
                for diagnostic in row.get("diagnostics", ()):
                    click.echo("Coverage diagnostic: " + diagnostic)
    elif not (decision and target == "all"):
        click.echo("No matching review targets in this recorded result.")
    click.echo(f"Review ledger: {review['path']} ({review['ledger_state']})")
    click.echo("Technical report: " + str(data.get("report") or "not recorded"))


def render_screening(data: dict, action: str, selector: str | None = None) -> None:
    """Display status, compact check inventory and explicitly bounded finding previews."""
    details = data["details"]
    checks = details.get("checks", [])
    scope = data["scope"].upper()
    if action == "docs":
        click.echo(render_table(f"RTL {scope} · Rule documentation", ("ID", "Check", "Scope and decision criteria"),
            ((rule["id"], rule["name"], fill(rule["purpose"], 70)) for rule in details["rules"])))
        click.echo("PASS is limited to observed structural facts; REVIEW retains unresolved obligations; FAIL is not waivable.")
        return
    selected_check = selected_crossing = None
    if action == "debug" and selector:
        if selector in {check["id"] for check in checks}:
            selected_check = selector
        elif selector.startswith(scope + "-X"):
            selected_crossing = selector
    status = [("Top", data["top"]), ("Interface", data["interface"]),
              ("Technical status", data["technical_status"]), ("Freshness", data["freshness"]),
              ("Integrity", data["integrity"]), ("Graph", data["upstream"])]
    if details:
        status.append(("Sequential elements", details.get("sequential_elements")))
        if "crossing_count" in details:
            status.append(("Observed crossings", details["crossing_count"]))
        status += [("Findings (not unique violations)", sum(c["finding_count"] for c in checks)),
                   ("Coverage diagnostics", len(details.get("limitations", ())))]
    if data.get("review"):
        status.append(("Review closure", data["review"]["status"]))
    click.echo(render_table(f"RTL {scope} · {action.upper()}", ("Field", "Value"), status))
    if action in {"run", "summary", "validate"}:
        # The result table already contains the essential status and counts.
        # Print the report pointer rather than repeating the entire check inventory.
        if data.get("report"):
            click.echo(f"Report: {data['report']}")
        if data.get("technical_status") == "FAIL":
            failed = [check["id"] for check in checks if check.get("status") == "FAIL"]
            if failed:
                click.echo("Failing checks: " + ", ".join(failed))
            click.echo("Technical FAIL; inspect failing checks with --show or --debug ID.")
        return
    if action in {"accept", "revoke"}:
        dimension, _, target = (selector or "").partition(":")
        if not target:
            target, dimension = dimension, "all"
        _render_review(data, target, dimension, True)
        return
    if action == "debug" and selector and not selected_check and not selected_crossing:
        for check in checks:
            for index, item in enumerate(check["findings"], 1):
                identifier = item.get("finding_id", f"{check['id']}-F{index:03d}")
                if selector == identifier:
                    click.echo(render_table(identifier, ("Field", "Value"),
                        ((key, _describe(value)) for key, value in item.items() if key != "rtl_trace")))
                    for line in _trace_lines(item, True):
                        click.echo(line)
        dimension, _, target = selector.partition(":")
        if not target:
            target, dimension = dimension, "all"
        _render_review(data, target, dimension, False)
        return
    if selected_crossing:
        matching = [(check, item) for check in checks for item in check["findings"]
                    if item.get("crossing_id") == selected_crossing]
        if len(matching) != 1:
            raise click.ClickException(f"Unknown recorded crossing: {selected_crossing}; use --show to list IDs")
        _, item = matching[0]
        click.echo(f"{selected_crossing} · {item['assessment']} · {item['protection']}")
        for key in ("source", "destination", "source_domain", "destination_domain", "assessment_reason",
                    "assessment_obligation", "obligation_status", "assessment_coverage", "review_reason", "related_checks"):
            if key in item:
                click.echo(f"{key.replace('_', ' ').capitalize()}: {_describe(item[key])}")
        click.echo(render_table("RTL endpoints", ("Source RTL", "Destination RTL", "Related RTL"), [_rtl_columns(item)]))
        reviews = _review_rows(data.get("review", {}), selected_crossing)
        if reviews:
            click.echo(render_table("Crossing review closure", ("Dimension", "State", "Reviewer"),
                ((row["dimension"], row["status"], row.get("decision", {}).get("reviewer", "—")) for row in reviews)))
        for line in _trace_lines(item, True):
            click.echo(line)
        for check in checks:
            for related in check["findings"]:
                if related is item or selected_crossing not in related.get("crossing_ids", ()):
                    continue
                click.echo(f"{check['id']} · {related['status']} · {related['message']}")
                if related.get("obligation"):
                    click.echo("Obligation: " + related["obligation"])
                for line in _trace_lines(related, False):
                    click.echo(line)
                click.echo(f"Full related references: fx {scope.lower()} --debug {check['id']} --itf {data['interface']}")
        click.echo(f"Report: {data.get('report') or 'not recorded'}")
        return
    if not details:
        return
    if action != "validate":
        counts = details.get("assessment_counts")
        if counts is not None:
            click.echo(render_table("Crossing assessment (observed structural subset)", ("Status", "Count"),
                                    ((status, counts.get(status, 0)) for status in ("PASS", "FAIL", "REVIEW"))))
            click.echo("PASS = observed topology only; not behavioral or physical signoff.")
        if "obligation_counts" in details:
            click.echo(render_table("Verification obligations (crossings)", ("State", "Count"),
                                    details["obligation_counts"].items()))
            click.echo("OPEN obligations remain even for structural PASS. See crossing detail.")
        _render_review(data, selected_check if action == "debug" else None, "all", False)
        if details.get("reset_groups"):
            click.echo(render_table("Authored reset contracts", ("Group", "Resets"),
                                    ((index, ", ".join(group)) for index, group in enumerate(details["reset_groups"], 1))))
        if details.get("reset_distribution"):
            click.echo(render_table("Reset distribution", ("Generator", "Receivers"),
                                    ((fill(group["generator"], 55), len(group["receivers"])) for group in details["reset_distribution"])))
        if details.get("review_counts"):
            click.echo(render_table("Crossing REVIEW reasons", ("Reason", "Count"),
                                    details["review_counts"].items()))
        domains = details.get("clock_domains" if scope == "CDC" else "reset_domains", [])
        if domains:
            click.echo(render_table("Observed domains", ("Signal", "Edge"),
                                    ((fill(name, 55), edge) for name, edge in domains)))
        if details.get("reset_type_counts"):
            click.echo(render_table("Reset classification", ("Type", "Registers"),
                                    details["reset_type_counts"].items()))
            sync_domains = details.get("synchronous_reset_domains", [])
            if sync_domains:
                click.echo(render_table("Synchronous reset domains", ("Signal", "Edge"), sync_domains))
        if details.get("protection_counts"):
            click.echo(render_table("Crossing classification", ("Protection", "Count"),
                                    details["protection_counts"].items()))
        visible = [c for c in checks if selected_check is None or c["id"] == selected_check]
        if visible:
            click.echo(render_table("Structural checks", ("ID", "Check", "Observation", "Coverage", "Count"),
                ((c["id"], fill(c["name"], 36), c.get("observation_status", c["status"]), c["coverage"] + ("*" if c.get("coverage_scope") else ""), c["finding_count"]) for c in visible)))
            if data.get("review"):
                review = data["review"]
                def check_state(check, dimension):
                    """Display review closure separately from the original check coverage."""
                    if review["status"] in {"STALE", "NOT_RUN", "INVALID"}:
                        return review["status"]
                    states = {row["status"] for row in _review_rows(review, check["id"], dimension)}
                    automatic = (dimension == "assessment" and check.get("observation_status", check["status"]) == "PASS"
                                 or dimension == "coverage" and check["coverage"] == "COMPLETE")
                    return next((state for state in ("FAIL", "OPEN", "PASS_REVIEWED") if state in states),
                                "PASS" if automatic else "N/A")
                click.echo(render_table("Check review closure", ("ID", "Assessment", "Obligations", "Coverage"),
                    ((c["id"], *(check_state(c, d) for d in ("assessment", "obligations", "coverage"))) for c in visible)))
            coverage_only = [c["id"] for c in visible if c.get("review_reason") == "COVERAGE_ONLY"]
            if coverage_only:
                click.echo("Coverage-only REVIEW (NO_FINDING, not a PASS): " + ", ".join(coverage_only))
            for check in visible:
                if check.get("coverage_scope"):
                    click.echo(f"* {check['id']}: {check['coverage_scope'].replace('_', ' ').lower()} only")
        if action in {"show", "debug"}:
            for check in visible:
                findings = check["findings"]
                if not findings:
                    continue
                count = min(10 if selected_check else 3, len(findings))
                if any(item.get("crossing_id") for item in findings):
                    click.echo(render_table("Crossing assessment and RTL endpoints",
                        ("Crossing", "Assessment", "Protection", "Obligation", "Coverage", "Source RTL", "Destination RTL"),
                        ((item["crossing_id"], item["assessment"], fill(item.get("protection", "—"), 22),
                          item.get("obligation_status", "—"), "OBSERVED" if item.get("assessment_coverage") else "—",
                          *_rtl_columns(item)[:2]) for item in findings[:count] if item.get("crossing_id"))))
                rows = []
                for index, item in enumerate(findings[:count], 1):
                    keys = ("source", "destination", "source_domain", "destination_domain", "protection",
                            "classification", "assessment_reason", "assessment_obligation", "event_signal", "logic_shapes", "declared_event_inputs", "other_boundary_inputs")
                    lines = [item["message"]]
                    if item.get("crossing_id"):
                        lines.insert(0, item["crossing_id"])
                    elif item.get("crossing_ids"):
                        lines.append("Related crossings: " + ", ".join(item["crossing_ids"]))
                    review_id = item.get("finding_id", f"{check['id']}-F{index:03d}")
                    lines.insert(0, review_id)
                    review_rows = _review_rows(data.get("review", {}), review_id)
                    if review_rows:
                        lines.append(f"Review target {review_id}: " + "; ".join(
                            f"{row['dimension']}={row['status']}" for row in review_rows))
                    lines.extend(f"{key.replace('_', ' ').capitalize()}: {_describe(item[key])}"
                                 for key in keys if key in item)
                    if selected_check:
                        lines.extend(f"{key.replace('_', ' ').capitalize()}: {_describe(value)}"
                                     for key, value in item.items()
                                     if key not in (*keys, "message", "status", "check", "assessment", "rtl_trace", "crossing_id", "crossing_ids"))
                    else:
                        if item.get("receivers"):
                            lines.append(f"Affected receivers: {len(item['receivers'])}")
                        if item.get("storage"):
                            lines.append(f"Observed storage: {len(item['storage'])} association(s)")
                        if item.get("obligation"):
                            lines.append(f"Obligation: {item['obligation']}")
                    lines.extend(_trace_lines(item, bool(selected_check)))
                    rows.append((review_id, item.get("assessment", item["status"]), _rtl_columns(item)[2], "\n".join(fill(line, 72, break_long_words=False, break_on_hyphens=False) for line in lines)))
                click.echo(render_table(f"{check['id']} · {count} of {len(findings)} findings",
                                        ("Finding", "Assessment" if any("assessment" in item for item in findings) else "Status", "RTL references", "Observation"), rows))
                if any(item.get("crossing_id") for item in findings):
                    click.echo(f"Trace one crossing: fx {scope.lower()} --debug {next(item['crossing_id'] for item in findings if item.get('crossing_id'))} --itf {data['interface']}")
                if count < len(findings):
                    if selected_check:
                        click.echo("Full inventory: use --json or summary.json; inspect any finding ID with --debug.")
                    else:
                        click.echo(f"More: fx {scope.lower()} --debug {check['id']} --itf {data['interface']}")
            limitations = details.get("limitations", [])
            if limitations and selected_check is None:
                groups = Counter(text.split(": ", 1)[0].split(" at ", 1)[0].split(" in ", 1)[0]
                                 for text in limitations)
                click.echo(render_table("Analysis coverage diagnostics (grouped)", ("Category", "Count"),
                                        ((fill(name, 60), count) for name, count in sorted(groups.items()))))
                click.echo("Full diagnostic instances are preserved in the report and JSON.")
    click.echo(f"Report: {data.get('report') or 'not recorded'}")
