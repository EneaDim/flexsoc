"""Bounded pre-scan RTL screening over the shared Slang structural facts."""

from collections import defaultdict

from flexsoc.tasks.dv.rtl.crossing.design import Design
from flexsoc.tasks.dv.rtl.crossing.findings import add_source_trace, analyze_result, finding


RULES = {
    "DFT-001": {"name": "Shift clock source", "purpose": "Check for an observed input clock with explicit SDC timing intent in the supplied shift mode."},
    "DFT-002": {"name": "Asynchronous reset during shift", "purpose": "Check that an observed asynchronous reset is held inactive by an explicit stable input assumption."},
    "DFT-003": {"name": "Sequential event coverage", "purpose": "Retain incomplete sequential event extraction as unresolved screening."},
    "DFT-004": {"name": "Synchronous reset during shift", "purpose": "Check inactivity of recognized synchronous resets under explicit shift assumptions."},
    "DFT-005": {"name": "Combinational event control", "purpose": "Retain unresolved clock/reset gating or mux controls in shift mode."},
    "DFT-006": {"name": "Scan clock partitioning", "purpose": "Require review of separate clock/edge partitions before stitching scan chains."},
}


def run_checks(design: Design, sdc: dict | None = None) -> dict:
    """Screen the supplied scan-shift assumptions without inferring scan insertion or ATPG."""
    details = sdc or {}
    values = {row["input"]: row["input_value"]
              for row in details.get("mode", {}).get("assignments", ())
              if row["status"] == "BOUND_INPUT"}
    declared = {row["domain"] for row in details.get("bindings", ())
                if row["status"] == "BOUND_PRIMARY"}
    checks = defaultdict(list)
    clocks = defaultdict(list)
    resets = defaultdict(list)
    sync_resets = defaultdict(list)
    incomplete = []
    for reg in sorted(design.registers.values(), key=lambda reg: (reg.name, reg.file, reg.line)):
        if not reg.events_complete:
            incomplete.append(reg)
        else:
            clocks[reg.clock, reg.edge].append(reg)
            if reg.reset:
                resets[reg.reset, reg.reset_edge].append(reg)
            if reg.synchronous_reset:
                sync_resets[reg.synchronous_reset, reg.synchronous_reset_edge].append(reg)

    consumed = set()
    domains = set()
    for (signal, edge), receivers in sorted(clocks.items()):
        root, bit, _ = design.event_root(signal)
        domain, effective_edge = design.domain(signal, edge)
        port = design.inputs.get(root) if bit is None else None
        if domain:
            domains.add((domain, effective_edge))
        if port in values:
            consumed.add(port)
            status, message = "FAIL", "Shift clock is held constant by the supplied mode"
        elif port is None or domain not in declared:
            status, message = "REVIEW", "Input shift clock with explicit SDC binding not established"
        else:
            continue
        item = finding("DFT-001", status, message, destination=receivers[0])
        item.update(event_signal=design.names.get(signal, signal), root=port,
                    receiver_count=len(receivers))
        checks["DFT-001"].append(item)

    for rule, groups in (("DFT-002", resets), ("DFT-004", sync_resets)):
        for (signal, edge), receivers in sorted(groups.items()):
            root, bit, inverted = design.event_root(signal)
            port = design.inputs.get(root) if bit is None else None
            kind = "asynchronous" if rule == "DFT-002" else "synchronous"
            # An asynchronous assertion event must agree with the observed reset guard.
            guard_known = rule == "DFT-004" or {reg.reset_guard_edge for reg in receivers} == {edge}
            if port not in values or edge not in {"posedge", "negedge"} or not guard_known:
                status, message = "REVIEW", f"Inactive {kind} reset not established in shift mode"
            else:
                consumed.add(port)
                if values[port] ^ int(inverted) != int(edge == "posedge"):
                    continue
                status, message = "FAIL", f"{kind.capitalize()} reset is asserted by the supplied shift mode"
            item = finding(rule, status, message, destination=receivers[0])
            item.update(event_signal=design.names.get(signal, signal), root=port,
                        receiver_count=len(receivers))
            checks[rule].append(item)

    # The event cone remains visible even when a different rule flags its root.
    # A resolved stable mux is not proof of glitch-free switching.
    events = defaultdict(list)
    for groups in (clocks, resets, sync_resets):
        for (signal, _), receivers in groups.items():
            events[signal].extend(receivers)
    controlled = set()
    for signal, receivers in sorted(events.items()):
        if not design.has_combination(signal):
            continue
        controlled.add(signal)
        root, _, _ = design.event_root(signal)
        if root in design.inputs:
            continue  # Stable input path established; transition review remains separate.
        _, inputs = design.frontier({(signal, None)})
        item = finding("DFT-005", "REVIEW", "Event control or bypass is not resolved in shift mode",
                       destination=receivers[0])
        item.update(event_signal=design.names.get(signal, signal),
                    boundary_inputs=sorted(design.inputs[endpoint] for endpoint in inputs),
                    receiver_count=len({(reg.name, reg.file, reg.line) for reg in receivers}))
        checks["DFT-005"].append(item)

    if len(domains) > 1:
        item = finding("DFT-006", "REVIEW", "Multiple clock/edge partitions require a scan stitching policy")
        item.update(clock_partitions=[list(domain) for domain in sorted(domains)],
                    obligation="Partition or explicitly qualify mixed-edge and mixed-clock scan chains during implementation.")
        checks["DFT-006"].append(item)

    for reg in incomplete:
        checks["DFT-003"].append(finding("DFT-003", "REVIEW",
                                        "Sequential event extraction is incomplete", destination=reg))
    limitations = set(design.limitations)
    if sdc is None:
        limitations.add("No scan-shift SDC supplied; test intent has not been established")
    else:
        # DFT directly consumes stable event input values that CDC/RDC only use
        # for mux selection. Do not remove any other resolver diagnostic.
        unused = details.get("mode", {}).get("unapplied_mux_inputs", {})
        applied = {message for port, message in unused.items() if port in consumed}
        limitations.update(message for message in details.get("diagnostics", ()) if message not in applied)
    inventory = {"DFT-001": clocks, "DFT-002": resets, "DFT-003": design.registers,
                 "DFT-004": sync_resets, "DFT-005": controlled, "DFT-006": domains}
    rules = {key: (rule["name"], checks[key],
                   "PARTIAL" if incomplete else "COMPLETE" if inventory[key] else "NOT_APPLICABLE",
                   rule["purpose"]) for key, rule in RULES.items()}
    result = analyze_result(rules, limitations)
    result["direct_mode_inputs"] = sorted(consumed)
    result["clock_partitions"] = [list(domain) for domain in sorted(domains)]
    add_source_trace(design, result, "dft", [])
    return result
