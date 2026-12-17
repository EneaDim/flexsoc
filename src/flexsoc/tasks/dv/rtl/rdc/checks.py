"""Independent reset-domain screening over elaborated register and control paths."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json

from flexsoc.tasks.design.rtl.graph.clock_reset import reconcile_domains
from flexsoc.tasks.dv.rtl.crossing.design import Design, _scalar
from flexsoc.tasks.dv.rtl.crossing.findings import add_source_trace, analyze_result, event_logic_findings, finding


# Rule catalog: the same descriptions are returned by the workspace-free docs action.
RULES = {
    'RDC-001': {"name": 'Reset event and domain identification',
        "purpose": 'Identify asynchronous reset events, including exact scalar aliases of an observed generated gate; review unresolved event identities.'},
    'RDC-002': {"name": 'Reset polarity consistency',
        "purpose": 'Compare observed reset edges with declared active polarity; fail inconsistent declared polarity.'},
    'RDC-003': {"name": 'Unknown reset domain',
        "purpose": 'Identify unresolved or undeclared reset origins; recognize generated gates with resolved declared boundary fan-in. Assertion safety remains in RDC-012/013.'},
    'RDC-004': {"name": 'Boundary reset type screening',
        "purpose": 'Inspect boundary inputs used as asynchronous resets; FAIL for a declared clock driving reset, REVIEW for undeclared reset inputs.'},
    'RDC-005': {"name": 'Direct asynchronous reset release screening',
        "purpose": 'Inspect direct asynchronous reset use; review external release synchronization.'},
    'RDC-006': {"name": 'Reset driven by incompatible clock domain',
        "purpose": 'Inspect registered reset drivers against receiving clock domains; flag incompatible or unresolved drivers.'},
    'RDC-007': {"name": 'Candidate reset synchronizer structure',
        "purpose": 'Recognize direct reset synchronizer structures and receiver associations; PASS for a qualified observed chain, with release and implementation obligations retained.'},
    'RDC-008': {"name": 'Candidate reset synchronizer intermediate fanout',
        "purpose": 'Inspect intermediate reset-chain fanout; flag unsafe or unestablished consumers.'},
    'RDC-009': {"name": 'Independent reset-domain crossing',
        "purpose": 'Inventory independent or unresolved reset-domain dependencies; distinguish recognized reset distribution from data transfer; review isolation or sequencing.'},
    'RDC-010': {"name": 'Async-reset to resetless crossing',
        "purpose": 'Inventory async-reset to resetless dependencies; review resetless capture safety.'},
    'RDC-011': {"name": 'Multiple reset-domain data reconvergence',
        "purpose": 'Inspect data reconvergence from multiple reset domains; review unresolved coherence.'},
    'RDC-012': {"name": 'Combinational reset driver screening',
        "purpose": 'Inspect combinational reset drivers; review glitch and assertion integrity assumptions.'},
    'RDC-013': {"name": 'Reset propagation consistency',
        "purpose": 'Inspect generated reset propagation and receiving domains; PASS for a qualified local chain covering every observed receiver, review unestablished roots.'},
    'RDC-014': {"name": 'Reset assertion/release sequencing obligation',
        "purpose": 'Group independent data paths by source/destination reset domain; review assertion/release ordering.'},
    'RDC-015': {"name": 'RDC isolation and data gating candidates',
        "purpose": 'Inspect guards of writes consuming the actual source; review temporal isolation through assertion and release.'},
    'RDC-016': {"name": 'RDC control clock/reset consistency',
        "purpose": 'Compare receiving control clock/reset domains and boundary controls; review incompatible or unknown intent.'},
    'RDC-017': {"name": 'Direct reset blocking polarity screening',
        "purpose": 'Inspect direct source-reset blocking polarity for every observed source-data write; PASS when all such writes are blocked, with temporal safety still reviewed by RDC-015.'},
    'RDC-018': {"name": 'IP boundary reset-domain consistency',
        "purpose": 'Compare boundary reset declarations and observed Graph reset facts; review unresolved or inconsistent intent.'},
}



@dataclass(frozen=True)
class ResetCrossing:
    """One possible asynchronous-reset launch with a distinct or unresolved domain."""

    source: str
    destination: str
    source_domain: tuple[str, str]
    destination_domain: tuple[str, str]
    resetless: bool
    source_reset_unresolved: bool = False


def generated_reset_origin(design: Design, signal: str) -> tuple[str, bool]:
    """Resolve exact scalar aliases to one observed combinational reset gate.

    This is signal identity only. A shared fan-in set is not a shared reset,
    and identifying a gate does not establish assertion or release safety.
    Reject ambiguous drivers and opaque or cyclic alias paths.
    """
    seen = set()
    inverted = False
    while signal and signal not in seen:
        seen.add(signal)
        if (signal in design.ambiguous_event_wires or signal in design.registers
                or signal in design.register_regions or signal in design.inputs
                or not _scalar(design.types.get(signal))):
            break
        if design.event_logic.get(signal) == "GATE" and signal in design.combinational:
            name = design.names.get(signal)
            if (name and name not in design.inputs.values()
                    and sum(value == name for value in design.names.values()) == 1):
                return signal, inverted
            break
        aliases = design.aliases.get(signal, set())
        if len(aliases) != 1 or aliases != design.links.get(signal, set()):
            break
        source = next(iter(aliases))
        inverted ^= (signal, source) in design.inverted
        signal = source
    return "", False


def generated_reset_inputs(design: Design, root: str) -> set[str] | None:
    """Resolve observed scalar gate/alias dependencies to boundary inputs only.

    Return None for opaque drivers, ambiguous writes, sequential roots or cycles.
    Dependency resolution is not an assertion truth-table or timing proof.
    """
    def visit(signal: str, active: frozenset[str]) -> set[str] | None:
        """Reject unresolved branches rather than silently dropping their fan-in."""
        if (signal in active or signal in design.ambiguous_event_wires
                or signal in design.registers or signal in design.register_regions
                or not _scalar(design.types.get(signal))):
            return None
        if signal in design.inputs:
            return {design.inputs[signal]} if not design.links.get(signal) else None
        incoming = design.links.get(signal, set())
        if not incoming or (design.event_logic.get(signal) != "GATE"
                            and (len(incoming) != 1 or incoming != design.aliases.get(signal, set()))):
            return None
        resolved = set()
        for source in incoming:
            branch = visit(source, active | {signal})
            if branch is None:
                return None
            resolved.update(branch)
        return resolved

    return visit(root, frozenset())


def reset_domain(design: Design, signal: str, edge: str) -> tuple[str, str]:
    """Keep generated assertion identities separate from local release lanes."""
    direct = design.domain(signal, edge)
    if direct[0] or edge not in {"posedge", "negedge"}:
        return direct
    root, inverted = generated_reset_origin(design, signal)
    if not root:
        return "", ""
    if inverted:
        edge = "negedge" if edge == "posedge" else "posedge"
    return design.names[root], edge


def find_crossings(design: Design) -> list[ResetCrossing]:
    """Find async-reset launch paths without treating unresolved events as resetless."""
    # Reset identities are properties of the extracted events, not of pairs.
    events = {(reg.reset or reg.synchronous_reset, reg.reset_edge or reg.synchronous_reset_edge)
              for reg in design.registers.values()}
    events.update((reg.reset, reg.reset_edge) for reg in design.registers.values() if reg.reset)
    domains = {event: reset_domain(design, *event) for event in events}
    # Incomplete event extraction does not establish that a launch is resetless.
    # Keep it as a possible asynchronous source with an unresolved domain.
    source_domains = {endpoint: domains[reg.reset, reg.reset_edge] if reg.events_complete and reg.clock else ("", "")
                      for endpoint, reg in design.registers.items()
                      if reg.reset or not reg.events_complete or not reg.clock}
    if not source_domains:
        return []
    possible_domains = set(source_domains.values())
    crossings = []
    for destination, dst in design.registers.items():
        complete = dst.events_complete and bool(dst.clock)
        b = domains[dst.reset or dst.synchronous_reset, dst.reset_edge or dst.synchronous_reset_edge] if complete else ("", "")
        resetless = not dst.reset and not dst.synchronous_reset and complete
        # All possible asynchronous launches must share a proven reset.
        if complete and not dst.synchronous_reset and not resetless and b[0] and possible_domains == {b}:
            continue
        for source in sorted(design.launch_bits(destination)):
            if source not in source_domains or source == destination:
                continue
            src = design.registers[source]
            source_unresolved = not src.events_complete or not src.clock
            if (not source_unresolved and complete and
                    (src.reset, src.reset_edge) == (dst.reset, dst.reset_edge)):
                continue
            a = source_domains[source]
            if not complete or dst.synchronous_reset or resetless or not a[0] or not b[0] or a != b:
                crossings.append(ResetCrossing(source, destination, a, b, resetless, source_unresolved))
    return crossings


# RDC-001 — reset identification
def check_reset_identification(design: Design) -> list[dict]:
    """Distinguish observed resetless processes from unresolved event/reset forms."""
    findings = []
    for reg in design.registers.values():
        if not reg.events_complete or not reg.clock:
            findings.append(finding("RDC-001", "REVIEW", "Event classification incomplete; asynchronous reset presence is unknown", destination=reg))
        elif reg.reset and not reset_domain(design, reg.reset, reg.reset_edge)[0]:
            findings.append(finding("RDC-001", "REVIEW", "Asynchronous reset event has no resolved normalized domain", destination=reg))
    return findings


# RDC-002 — polarity
def check_polarity(design: Design, config: dict) -> list[dict]:
    """Compare resolved asynchronous reset event edges against declared polarity."""
    expected = {d.get("reset"): d.get("reset_polarity") for d in config.get("clock_domains", [])}
    findings = []
    for r in design.registers.values():
        signal = r.reset or r.synchronous_reset
        if not signal:
            continue
        root, edge = reset_domain(design, signal, r.reset_edge or r.synchronous_reset_edge)
        polarity = expected.get(root)
        if polarity in {"active_low", "active_high"} and edge != (
                "negedge" if polarity == "active_low" else "posedge"):
            findings.append(finding("RDC-002", "FAIL", "Normalized reset edge conflicts with declared polarity", destination=r))
        if r.reset_guard_edge and r.reset_guard_edge != r.reset_edge:
            findings.append(finding("RDC-002", "FAIL", "Reset condition conflicts with event edge", destination=r))
    return findings


# RDC-003 — domains
def check_domains(design: Design, config: dict) -> list[dict]:
    """Report unresolved or undeclared boundary reset origins."""
    declared = {d.get("reset") for d in config.get("clock_domains", [])}
    findings = []
    for reg in design.registers.values():
        if not reg.reset:
            continue
        root, _ = generated_reset_origin(design, reg.reset)
        if root:
            names = generated_reset_inputs(design, root)
            if reset_domain(design, reg.reset, reg.reset_edge)[0] and names and names <= declared:
                # Local identity and declared boundary fan-in are established.
                # RDC-012/013 retain the combinational assertion obligations.
                continue
        if (not reset_domain(design, reg.reset, reg.reset_edge)[0] or root
                or (design.event_root(reg.reset)[0] in design.inputs and design.origin(reg.reset) not in declared)):
            findings.append(finding("RDC-003", "REVIEW", "Unresolved or undeclared asynchronous reset", destination=reg))
    return findings


# RDC-009, RDC-010 — crossings
def check_crossings(design: Design, crossings: list[ResetCrossing]) -> tuple[list[dict], list[dict]]:
    """Describe independent and resetless receiving hazards separately."""
    independent, resetless = [], []
    for crossing in crossings:
        src, dst = design.registers[crossing.source], design.registers[crossing.destination]
        if crossing.resetless and not crossing.source_reset_unresolved:
            target = resetless
            item = finding("RDC-010", "REVIEW", "Async-reset source to destination without observed async reset", src, dst)
        else:
            target = independent
            message = ("Source reset event classification incomplete; asynchronous reset presence is unknown"
                       if crossing.source_reset_unresolved else "Independent or unresolved reset domains")
            item = finding("RDC-009", "REVIEW", message, src, dst)
        item.update(source_domain=list(crossing.source_domain), destination_domain=list(crossing.destination_domain),
                    source_reset_unresolved=crossing.source_reset_unresolved,
                    destination_resetless=crossing.resetless,
                    destination_reset_type=("unresolved" if not dst.events_complete or not dst.clock else
                                            "asynchronous" if dst.reset else "synchronous" if dst.synchronous_reset else
                                            "no_observed_reset" if crossing.resetless else "unresolved"))
        target.append(item)
    return independent, resetless


# RDC-005, RDC-006 — reset drivers
def check_reset_drivers(design: Design, config: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Identify observed reset drivers and direct asynchronous reset inputs."""
    direct, incompatible = [], []
    relations = {frozenset(r["clocks"]): r["relation"] for r in (config or {}).get("clock_relationships", ())}
    grouped = {}
    for dst in design.registers.values():
        if not dst.reset:
            continue
        origin = design.origin(dst.reset)
        if origin:
            clock = design.domain(dst.clock, dst.edge)
            key = (reset_domain(design, dst.reset, dst.reset_edge), clock,
                   "" if clock[0] else dst.clock, "" if clock[0] else dst.edge, origin)
            if key not in grouped:
                item = finding("RDC-005", "REVIEW", f"Direct asynchronous reset {origin}; release synchronization not established", destination=dst)
                item.update(reset_domain=list(key[0]), clock_domain=list(key[1]), receivers=[], receiver_locations=[],
                            obligation="Establish synchronized reset release for the receiving clock, including external reset intent if applicable.")
                grouped[key] = item
                direct.append(item)
            grouped[key]["receivers"].append(dst.name)
            grouped[key]["receiver_locations"].append({"name": dst.name, "file": dst.file, "line": dst.line})
        for source in sorted(design.sources(frozenset({dst.reset}))):
            src = design.registers[source]
            a = design.domain(src.clock, src.edge)
            b = design.domain(dst.clock, dst.edge)
            if not a[0] or not b[0] or a != b:
                root, _, _ = design.event_root(dst.reset)
                definite = (a[0] and b[0] and root == source and not design.limitations
                            and relations.get(frozenset((a[0], b[0]))) == "asynchronous")
                item = finding("RDC-006", "FAIL" if definite else "REVIEW", "Reset driver clock differs or is unresolved", src, dst)
                item.update(source_domain=list(a), destination_domain=list(b),
                            obligation="Establish reset synchronization in the receiving clock domain.")
                incompatible.append(item)
    return direct, incompatible


# RDC-004 — reset type
def check_reset_type(design: Design, config: dict) -> list[dict]:
    """Flag known non-reset boundary inputs used as asynchronous reset drivers."""
    declared = {d.get("reset") for d in config.get("clock_domains", [])}
    clocks = {d.get("clock") for d in config.get("clock_domains", [])}
    if not any(declared) and not any(clocks):
        return []
    return [finding("RDC-004", "FAIL" if design.origin(r.reset) in clocks else "REVIEW",
                    "Reset is driven by a declared clock, not a reset" if design.origin(r.reset) in clocks else
                    "Reset is driven by an input not declared as a reset", destination=r)
            for r in design.registers.values() if r.reset and design.origin(r.reset)
            and design.origin(r.reset) not in declared
            and (any(declared) or design.origin(r.reset) in clocks)]

# RDC-012 — combinational reset drivers
def check_reset_glitch(design: Design, config: dict) -> list[dict]:
    """Group non-transparent combinational reset paths and expose their drivers."""
    return event_logic_findings(design, config, reset=True)


# RDC-011 — reset reconvergence
def check_reset_reconvergence(design: Design) -> list[dict]:
    """Identify observed data paths arriving from multiple asynchronous reset domains."""
    findings = []
    events = {(reg.reset, reg.reset_edge) for reg in design.registers.values() if reg.reset}
    normalized = {event: reset_domain(design, *event) for event in events}
    # The existing rule requires two distinct resolved asynchronous domains.
    if len({domain for domain in normalized.values() if domain[0]}) < 2:
        return findings
    for endpoint, dst in design.registers.items():
        domains = {s: normalized[design.registers[s].reset, design.registers[s].reset_edge]
                   for s in design.launch_bits(endpoint) if design.registers[s].reset}
        if len({domain for domain in domains.values() if domain[0]}) < 2:
            continue
        grouped = defaultdict(set)
        grouped_sources = defaultdict(set)
        for launches, lanes in design.receiving_launch_groups(endpoint).items():
            known = tuple(sorted({domains[s] for s in launches & domains.keys() if domains[s][0]}))
            if len(known) > 1:
                grouped[known].update(lanes)
                grouped_sources[known].update(s for s in launches & domains.keys() if domains[s] in known)
        for known, lanes in sorted(grouped.items()):
            item = finding("RDC-011", "REVIEW", "Data paths from multiple reset domains reconverge", destination=dst)
            item.update(source_domains=[list(domain) for domain in known],
                        sources=sorted(design.registers[s].name for s in grouped_sources[known]),
                        receiving_lanes=sorted(bit for bit in lanes if bit is not None),
                        whole_or_unknown=None in lanes)
            findings.append(item)
    return findings


# RDC-007, RDC-008 — reset synchronizers
def check_reset_synchronizers(design: Design) -> tuple[list[dict], list[dict]]:
    """Recognize scalar and packed constant-release chains; report unknown shapes or taps."""
    structure, fanout = [], []
    for dst in design.registers.values():
        event = dst.reset or dst.synchronous_reset
        final_id, lane, inverted = design.event_root(event)
        if final_id not in design.registers:
            continue
        final = design.registers[final_id]
        clock = design.domain(dst.clock, dst.edge)
        expected = 0 if (dst.reset_edge or dst.synchronous_reset_edge) == "negedge" else 1
        expected ^= int(inverted)
        reset = reset_domain(design, final.reset, final.reset_edge)
        if lane is not None:
            shift = design.reset_shifts.get(final_id)
            if (not shift or shift[0] != expected or lane != shift[1][-1]
                    or not dst.events_complete or not final.events_complete or not final.reset or final.reset_guard_edge != final.reset_edge
                    or not clock[0] or design.domain(final.clock, final.edge) != clock):
                structure.append(finding("RDC-007", "REVIEW", "Selected reset lane lacks a proven full packed release chain", final, dst))
                continue
            intermediate = set(shift[1][:-1])
            tapped = []
            # The packed register's own shift feedback is not a functional tap.
            for endpoint, consumer in design.registers.items():
                if endpoint != final_id:
                    reads = design.launch_bits(endpoint).get(final_id, set())
                    if reads and (None in reads or reads & intermediate):
                        tapped.append(consumer.name)
                for event in (consumer.clock, consumer.reset, consumer.synchronous_reset):
                    driver, event_lane, _ = design.event_root(event)
                    if driver == final_id and (event_lane is None or event_lane in intermediate):
                        tapped.append(consumer.name)
            for output in design.outputs:
                reads = design.frontier({(output, None)})[0].get(final_id, set())
                if reads and (None in reads or reads & intermediate):
                    tapped.append(design.names.get(output, output))
            if tapped:
                item = finding("RDC-008", "REVIEW", "Packed reset-release intermediate lanes have observed consumers", final, dst)
                item.update(consumers=sorted(set(tapped)), lanes=list(shift[1]), asserted_level=expected)
                fanout.append(item)
            else:
                item = finding("RDC-007", "PASS", "Packed constant-release reset synchronizer topology observed", final, dst)
                item.update(lanes=list(shift[1]), asserted_level=expected,
                            obligation="Verify asynchronous assertion, recovery/removal timing and physical reset synchronization.")
                structure.append(item)
            continue
        chain = [final_id]
        current = final
        while (current.scalar and current.reset_value == expected and current.reset_guard_edge
               and current.reset_guard_edge == current.reset_edge and reset[0] and clock[0]
               and reset_domain(design, current.reset, current.reset_edge) == reset
               and design.domain(current.clock, current.edge) == clock):
            if current.release_value == 1 - expected:
                break
            previous, inv = design.trace_alias(current.direct_data)
            if inv or previous not in design.registers or previous in chain:
                break
            chain.append(previous)
            current = design.registers[previous]
        valid = (len(chain) >= 2 and dst.events_complete
                 and all(design.registers[stage].events_complete for stage in chain)
                 and current.release_value == 1 - expected and current.scalar
                 and current.reset_value == expected and current.reset_guard_edge == current.reset_edge
                 and reset[0] and clock[0] and reset_domain(design, current.reset, current.reset_edge) == reset
                 and design.domain(current.clock, current.edge) == clock)
        if not valid:
            structure.append(finding("RDC-007", "REVIEW", "Sequential reset driver lacks a proven simple reset-release chain", final, dst))
            continue
        tapped = []
        for index, stage in enumerate(chain[1:], 1):
            if (design.consumers(stage) - {chain[index - 1]} or design.event_consumers(stage)
                    or design.drives_output(stage)):
                tapped.append(stage)
                fanout.append(finding("RDC-008", "REVIEW", "Reset synchronizer intermediate stage has functional consumers", design.registers[stage], dst))
        if not tapped:
            item = finding("RDC-007", "PASS", "Scalar constant-release reset synchronizer topology observed", final, dst)
            item.update(chain=[design.registers[e].name for e in reversed(chain)], asserted_level=expected,
                        obligation="Verify asynchronous assertion, recovery/removal timing and physical reset synchronization.")
            structure.append(item)
    # Packed and scalar reset chains may drive many receivers. Preserve the
    # receiver inventory but report each identical reset/clock shape once.
    groups = {}
    for item in (*structure, *fanout):
        receiver = item["destination"]["name"]
        key = (item["check"], item["message"], item["source"]["name"],
               tuple(item.get("lanes", ())), tuple(item.get("chain", ())), tuple(item.get("consumers", ())), item.get("asserted_level"))
        # Do not merge unknown or invalid shapes with a candidate observation.
        if "lanes" not in item and "chain" not in item:
            key += (receiver,)
        if key not in groups:
            groups[key] = item
            item["receivers"] = []
            item["receiver_locations"] = []
        groups[key]["receivers"].append(receiver)
        groups[key]["receiver_locations"].append(item["destination"])
    return ([item for item in groups.values() if item["check"] == "RDC-007"],
            [item for item in groups.values() if item["check"] == "RDC-008"])


# RDC-013 — reset propagation
def check_reset_propagation(design: Design, config: dict, synchronizers: list[dict]) -> list[dict]:
    """Resolve recognized local distribution; retain unknown reset roots for review."""
    declared = {d.get("reset") for d in config.get("clock_domains", []) if d.get("reset")}
    findings = []
    groups = {}
    for reg in design.registers.values():
        if not reg.reset or design.origin(reg.reset) in declared:
            continue
        domain = reset_domain(design, reg.reset, reg.reset_edge)
        key = (domain, "" if domain[0] else reg.reset, reg.reset_edge)
        if key in groups:
            groups[key]["receivers"].append(reg.name)
            groups[key]["receiver_locations"].append({"name": reg.name, "file": reg.file, "line": reg.line})
            continue
        drivers, inputs = design.frontier({(reg.reset, None)})
        roots = {design.inputs[signal] for signal in inputs}
        driver_resets = {reset_domain(design, design.registers[e].reset, design.registers[e].reset_edge)
                         for e in drivers if design.registers[e].reset}
        item = finding("RDC-013", "REVIEW", "Reset propagation is generated, non-transparent or not established by declared boundary intent", destination=reg)
        item.update(boundary_inputs=sorted(roots), sequential_drivers=[design.registers[e].name for e in sorted(drivers)],
                    upstream_reset_domains=[list(domain) for domain in sorted(driver_resets)],
                    reset_domain=list(domain), receivers=[reg.name], receiver_locations=[item["destination"]])
        groups[key] = item
        findings.append(item)
    # Match the entire observed receiver set to a qualified release chain.
    # The upstream combinational assertion root remains a separate review.
    for item in findings:
        if len(item["sequential_drivers"]) != 1 or item["boundary_inputs"]:
            continue
        driver = item["sequential_drivers"][0]
        locations = {(r["name"], r["file"], r["line"]) for r in item["receiver_locations"]}
        qualified = {(r["name"], r["file"], r["line"])
                     for chain in synchronizers if chain["status"] == "PASS" and chain["source"]["name"] == driver
                     for r in chain["receiver_locations"]}
        if locations and locations <= qualified and sum(r.name == driver for r in design.registers.values()) == 1:
            item.update(status="PASS", message="Observed reset propagation from a qualified local release chain; see RDC-007 for residual timing obligations")
    return findings


# RDC-014 — reset sequencing
def check_reset_sequencing(design: Design, crossings: list[ResetCrossing]) -> list[dict]:
    """Generate ordering obligations for observed independent reset-domain pairs."""
    groups: dict[tuple[tuple[str, str], tuple[str, str], bool, bool], list[ResetCrossing]] = defaultdict(list)
    for crossing in crossings:
        groups[(crossing.source_domain, crossing.destination_domain, crossing.resetless,
                crossing.source_reset_unresolved)].append(crossing)
    findings = []
    for (a, b, resetless, unresolved), group in groups.items():
        item = finding("RDC-014", "REVIEW", "Reset assertion/release ordering requires behavioral verification")
        item.update(source_domain=list(a), destination_domain=list(b), destination_resetless=resetless,
                    source_reset_unresolved=unresolved, crossing_count=len(group),
                    example_source=design.registers[group[0].source].name,
                    example_destination=design.registers[group[0].destination].name,
                    obligation=("Resolve source reset event classification before assessing reset assertion/release ordering."
                                if unresolved else "Prove destination reset or isolation protects every permitted asynchronous source reset assertion and release sequence."))
        findings.append(item)
    return findings


# RDC-015, RDC-016, RDC-017 — isolation controls
def check_isolation_controls(design: Design, crossings: list[ResetCrossing]) -> tuple[list[dict], list[dict], list[dict]]:
    """Inspect receiving guards, their domains, and simple per-write blocking levels.

    General isolation gates, temporal reset sequences and data stability are
    not proven here. Direct guard polarity is only a structural observation.
    """
    isolation, consistency, polarity = [], {}, []
    checked_registers, checked_inputs = set(), set()
    previous_destination = None
    write_sources = []
    control_frontiers = {}
    inventories = {}
    for crossing in crossings:
        src, dst = design.registers[crossing.source], design.registers[crossing.destination]
        writes = design.register_writes.get(crossing.destination)
        # Crossings are produced by receiving endpoint. Retain only the current
        # endpoint's write frontiers, not a design-wide unbounded cache.
        if crossing.destination != previous_destination:
            write_sources = [(write, set(design.frontier(set(write.reads))[0]),
                              set(design.frontier(set(write.reads | write.controls))[0]))
                             for write in writes or ()]
            previous_destination = crossing.destination
            checked_registers.clear()
            checked_inputs.clear()
            control_frontiers.clear()
            inventories.clear()
        if writes is None:
            # Authored signal-level designs may have only a control inventory.
            reads = frozenset(design.register_controls.get(crossing.destination, ()))
        else:
            # Do not attribute controls of unrelated writes to this crossing.
            relevant = [write for write, _, sources in write_sources if crossing.source in sources]
            reads = frozenset(ref for write in relevant for ref in write.controls)
        # Crossings into one receiver often consume the same guarded writes.
        # Keep the query results only for this receiving endpoint.
        if reads not in control_frontiers:
            control_frontiers[reads] = design.frontier(reads)
        ctrl_regs, ctrl_inputs = control_frontiers[reads]
        # Only a guard attached to a write consuming the actual source is
        # eligible for the simple polarity screen.
        reset_root, reset_lane, reset_inverted = (design.event_root(src.reset) if not crossing.source_reset_unresolved
                                                   else ("", None, False))
        active = (0 if src.reset_edge == "negedge" else 1) ^ int(reset_inverted)
        write_levels = []
        for write, data_sources, _ in write_sources:
            if crossing.source not in data_sources:
                continue
            levels = set()
            for guard, level in write.conditions:
                root, lane, inverted = design.event_root(guard)
                if reset_root and (root, lane) == (reset_root, reset_lane):
                    levels.add(level ^ int(inverted))
            write_levels.append(levels)
        direct_guard = any(write_levels)
        all_blocked = direct_guard and all(levels == {1 - active} for levels in write_levels)
        item = finding("RDC-015", "REVIEW",
                       "Source reset event classification incomplete; isolation safety is unproven" if crossing.source_reset_unresolved else
                       "Direct source-reset blocking candidate observed; isolation safety is unproven" if all_blocked else
                       "Receiving control candidates observed; isolation safety is unproven" if ctrl_regs or ctrl_inputs else
                       "No receiving write guard/select control observed; isolation may be absent or outside this analysis", src, dst)
        if reads not in inventories:
            inventories[reads] = ([design.registers[e].name for e in sorted(ctrl_regs)],
                                  sorted(design.inputs[e] for e in ctrl_inputs))
        control_registers, control_inputs = inventories[reads]
        item.update(control_registers=control_registers,
                    control_inputs=control_inputs,
                    direct_reset_guard=direct_guard, all_observed_writes_blocked=all_blocked,
                    obligation="Prove isolation or gating prevents capture during independent reset assertion and remains valid through release.")
        isolation.append(item)
        clock = design.domain(dst.clock, dst.edge)
        reset = reset_domain(design, dst.reset, dst.reset_edge)
        # A control-domain diagnostic depends on its receiver, not the data launch.
        for endpoint in sorted(set(ctrl_regs) - checked_registers):
            control = design.registers[endpoint]
            ctrl_clock = design.domain(control.clock, control.edge)
            ctrl_reset = reset_domain(design, control.reset, control.reset_edge)
            same_reset = design.same_reset(dst, control)
            if not clock[0] or ctrl_clock != clock or not same_reset:
                item = finding("RDC-016", "REVIEW", "Receiving control has a different or unresolved clock/reset domain", control, dst)
                item.update(control_clock=list(ctrl_clock), destination_clock=list(clock),
                            control_reset=list(ctrl_reset), destination_reset=list(reset))
                consistency[json.dumps(item, sort_keys=True)] = item
        checked_registers.update(ctrl_regs)
        for input_id in sorted(ctrl_inputs - checked_inputs):
            item = dict(finding("RDC-016", "REVIEW", f"Boundary control {design.inputs[input_id]}: external clock/reset relationship is unproven", destination=dst), port=design.inputs[input_id])
            consistency[json.dumps(item, sort_keys=True)] = item
        checked_inputs.update(ctrl_inputs)
        if direct_guard:
            item = finding("RDC-017", "PASS" if all_blocked else "REVIEW",
                           "Every observed source-data write has a direct guard at the deasserted reset level; temporal blocking remains unproven" if all_blocked else
                           "Direct reset guard does not block every observed source-data write during assertion", src, dst)
            item.update(asserted_level=active, write_guard_levels=[sorted(levels) for levels in write_levels],
                        obligation="Verify blocking polarity, asynchronous assertion response and safe deassertion for all reachable sequences." if not all_blocked else "")
            polarity.append(item)
    return isolation, list(consistency.values()), polarity


# RDC-018 — boundary
def check_boundary(design: Design, config: dict, ports: tuple[dict, ...] | None) -> list[dict] | None:
    """Check declared reset boundary intent and observed per-clock reset associations."""
    if ports is None:
        return None
    findings = [dict(finding("RDC-018", "REVIEW", str(issue)), port=issue.signal)
                for issue in reconcile_domains(config.get("clock_domains", []), ports)
                if issue.code in {"INVALID_RESET_INPUT", "RESET_CLOCK_CONFLICT", "UNCONFIGURED_RESET", "AMBIGUOUS_EDGE"}]
    expected = {d["clock"]: d.get("reset") for d in config.get("clock_domains", [])}
    for reg in design.registers.values():
        clock, reset = design.origin(reg.clock), design.origin(reg.reset)
        if clock in expected and reset and reset != expected[clock]:
            item = finding("RDC-018", "REVIEW", "Observed boundary reset differs from the configured clock-domain association", destination=reg)
            item.update(clock=clock, expected_reset=expected[clock], observed_reset=reset)
            findings.append(item)
    return findings


def run_checks(design: Design, config: dict, ports: tuple[dict, ...] | None = None,
               *, clockless: bool = False) -> dict:
    """Execute independent RDC checks and expose all unproven obligations."""
    crossings = find_crossings(design)
    independent, resetless = check_crossings(design, crossings)
    direct, incompatible = check_reset_drivers(design, config)
    structure, fanout = check_reset_synchronizers(design)
    # A reset generator feeding a recognized synchronous reset guard is reset
    # distribution, not an independent data transfer. Preserve its crossing ID
    # and sources; never classify a functional data use as reset distribution.
    qualified_receivers = {(item["source"]["name"], receiver) for item in structure
                           if "chain" in item or "lanes" in item for receiver in item["receivers"]}
    distributions = set()
    for crossing in crossings:
        src, dst = design.registers[crossing.source], design.registers[crossing.destination]
        root, lane, _ = design.event_root(dst.synchronous_reset)
        writes = design.register_writes.get(crossing.destination, ())
        if (not crossing.source_reset_unresolved and dst.events_complete and dst.clock
                and dst.synchronous_reset and not dst.reset and root == crossing.source and writes
                and (src.name, dst.name) in qualified_receivers
                and all(crossing.source not in design.frontier(set(write.reads))[0] for write in writes)
                and design.launch_bits(crossing.destination).get(crossing.source) == {lane}
                and all(any(design.event_root(guard) == design.event_root(dst.synchronous_reset)
                            for guard, _ in write.conditions)
                        for write in writes if crossing.source in design.frontier(set(write.controls))[0])):
            distributions.add(crossing)
    data_crossings = [crossing for crossing in crossings if crossing not in distributions]
    isolation, consistency, polarity = check_isolation_controls(design, data_crossings)
    isolation_by_crossing = dict(zip(data_crossings, isolation, strict=True))
    # Polarity comparison is independently decidable for observed, fully
    # resolved declared reset events. Unrelated data-path gaps remain in the
    # overall result and coverage remains PARTIAL, never design-wide PASS.
    expected = {d.get("reset"): d.get("reset_polarity") for d in config.get("clock_domains", ())}
    resets = [r for r in design.registers.values() if r.reset or r.synchronous_reset]
    local_polarity = (bool(resets) and all(r.events_complete for r in design.registers.values())
                      and all(expected.get(reset_domain(design, r.reset or r.synchronous_reset, r.reset_edge or r.synchronous_reset_edge)[0])
                              in {"active_low", "active_high"} for r in resets))
    observed_reset_scope = "OBSERVED_REGISTER_RESET_EVENTS" if design.registers else ""
    boundary_checks = check_boundary(design, config, ports)
    checks = {
        "RDC-001": (RULES["RDC-001"]["name"], check_reset_identification(design), "PARTIAL", observed_reset_scope),
        "RDC-002": (RULES["RDC-002"]["name"], check_polarity(design, config), "PARTIAL",
                    "OBSERVED_DECLARED_RESET_EVENTS" if local_polarity else ""),
        "RDC-003": (RULES["RDC-003"]["name"], check_domains(design, config), "PARTIAL", observed_reset_scope),
        "RDC-004": (RULES["RDC-004"]["name"], check_reset_type(design, config)),
        "RDC-005": (RULES["RDC-005"]["name"], direct),
        "RDC-006": (RULES["RDC-006"]["name"], incompatible),
        "RDC-007": (RULES["RDC-007"]["name"], structure),
        "RDC-008": (RULES["RDC-008"]["name"], fanout),
        "RDC-009": (RULES["RDC-009"]["name"], independent),
        "RDC-010": (RULES["RDC-010"]["name"], resetless),
        "RDC-011": (RULES["RDC-011"]["name"], check_reset_reconvergence(design)),
        "RDC-012": (RULES["RDC-012"]["name"], check_reset_glitch(design, config)),
        "RDC-013": (RULES["RDC-013"]["name"], check_reset_propagation(design, config, structure)),
        "RDC-014": (RULES["RDC-014"]["name"], check_reset_sequencing(design, data_crossings), "OBLIGATION_ONLY"),
        "RDC-015": (RULES["RDC-015"]["name"], isolation),
        "RDC-016": (RULES["RDC-016"]["name"], consistency),
        "RDC-017": (RULES["RDC-017"]["name"], polarity),
        "RDC-018": (RULES["RDC-018"]["name"], boundary_checks),
    }
    if clockless:
        # The direct scope established the absence of sequential structure from
        # the Graph. Keep boundary diagnostics; other empty checks are inapplicable.
        checks = {key: (check[0], check[1], "NOT_APPLICABLE")
                  if key != "RDC-018" and check[1] == [] else check
                  for key, check in checks.items()}
        if boundary_checks == []:
            checks["RDC-018"] = (RULES["RDC-018"]["name"], [], "COMPLETE")
    result = analyze_result(checks, design.limitations)
    result["reset_domains"] = sorted({reset_domain(design, r.reset, r.reset_edge) for r in design.registers.values()
                                      if r.reset and reset_domain(design, r.reset, r.reset_edge)[0]})
    result["synchronous_reset_domains"] = sorted({reset_domain(design, r.synchronous_reset, r.synchronous_reset_edge)
                                                  for r in design.registers.values() if r.synchronous_reset
                                                  and reset_domain(design, r.synchronous_reset, r.synchronous_reset_edge)[0]})
    result["reset_type_counts"] = {kind: sum(1 for r in design.registers.values() if kind == (
        "unresolved" if not r.events_complete or not r.clock
        or (r.reset and not reset_domain(design, r.reset, r.reset_edge)[0])
        or (r.synchronous_reset and not reset_domain(design, r.synchronous_reset, r.synchronous_reset_edge)[0]) else
        "asynchronous" if r.reset else "synchronous" if r.synchronous_reset else "no_observed_reset"))
        for kind in ("asynchronous", "synchronous", "no_observed_reset", "unresolved")}
    # An independent async reset hazard cannot be dismissed by a CDC chain
    # or by a synchronous destination reset. Existing isolation candidates
    # are not a temporal proof, so these observed paths remain REVIEW.
    traced = []
    independent_items, resetless_items = iter(independent), iter(resetless)
    groups = [set(group) for group in config.get("reset_groups", ())]
    distribution_groups = defaultdict(list)
    for crossing in crossings:
        item = next(resetless_items if crossing.resetless and not crossing.source_reset_unresolved else independent_items)
        traced.append((item, crossing.source, crossing.destination))
        if crossing in distributions:
            item.update(protection="RESET_DISTRIBUTION", crossing_kind="RESET_DISTRIBUTION", assessment="PASS",
                        assessment_reason="Observed local reset-release chain feeding a synchronous reset guard, not a functional data RHS",
                        assessment_scope="OBSERVED_RESET_DISTRIBUTION_TOPOLOGY",
                        assessment_obligation="Verify reset assertion, pulse width, release timing and physical reset implementation")
            distribution_groups[crossing.source].append(design.registers[crossing.destination].name)
            item["message"] = "Recognized reset distribution dependency; inspect RDC-007 for the release chain"
            continue
        control = isolation_by_crossing[crossing]
        protection = ("DIRECT_RESET_BLOCKING_CANDIDATE" if control["all_observed_writes_blocked"] else
                      "CONTROL_CANDIDATE" if control["control_registers"] or control["control_inputs"] else
                      "NOT_ESTABLISHED")
        coordinated = (not crossing.resetless and bool(crossing.source_domain[0]) and bool(crossing.destination_domain[0])
                       and any({crossing.source_domain[0], crossing.destination_domain[0]} <= group for group in groups))
        item.update(protection=protection, crossing_kind="DATA_OR_CONTROL", assessment="REVIEW", assessment_reason=control["message"],
                    reset_relationship="COORDINATED_EPOCH" if coordinated else "UNSPECIFIED",
                    assessment_scope="OBSERVED_CROSSING",
                    assessment_obligation=("Verify the authored coordinated reset epoch: quiesce consumers before assertion, keep traffic blocked until all local releases; no independent reset operation"
                                           if coordinated else "Resolve source reset event classification before assessing isolation"
                                           if crossing.source_reset_unresolved else "Establish reset isolation or safe sequencing"))
    result["crossing_count"] = len(crossings)
    result["assessment_counts"] = {status: sum(item["assessment"] == status for item, _, _ in traced)
                                   for status in ("PASS", "FAIL", "REVIEW")}
    result["reset_groups"] = [sorted(group) for group in groups]
    # Report common assertion topology without declaring simultaneous release.
    assertion_roots = defaultdict(set)
    for item in structure:
        if item["status"] != "PASS":
            continue
        sources = [reg for reg in design.registers.values() if reg.name == item["source"]["name"]]
        if len(sources) == 1:
            reg = sources[0]
            root, _ = generated_reset_origin(design, reg.reset)
            if root:
                assertion_roots[reset_domain(design, reg.reset, reg.reset_edge)].add(reg.name)
    result["generated_reset_assertions"] = [
        {"domain": list(domain), "release_chains": sorted(chains),
         "obligation": "Common observed assertion signal; local release ordering and implementation timing remain unproven."}
        for domain, chains in sorted(assertion_roots.items())]
    result["reset_distribution"] = [{"generator": design.registers[source].name, "receivers": sorted(receivers)}
                                    for source, receivers in sorted(distribution_groups.items(), key=lambda entry: design.registers[entry[0]].name)]
    result["protection_counts"] = dict(sorted(Counter(item["protection"] for item in independent + resetless).items()))
    add_source_trace(design, result, "rdc", traced)
    return result
