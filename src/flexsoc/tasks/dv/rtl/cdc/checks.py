"""Explicit CDC structural rules over elaborated register and packed data paths."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from flexsoc.tasks.design.rtl.graph.clock_reset import reconcile_domains
from flexsoc.tasks.dv.rtl.crossing.design import Design
from flexsoc.tasks.dv.rtl.crossing.findings import add_source_trace, analyze_result, event_logic_findings, finding


# Rule catalog: the same descriptions are returned by the workspace-free docs action.
RULES = {
    'CDC-001': {"name": 'Clock domain identification',
        "purpose": 'Resolve sequential clock events and normalized domains; review incomplete or unresolved events.'},
    'CDC-002': {"name": 'Clock relationship validation',
        "purpose": 'Compare observed distinct-clock pairs with declared relationships; review unspecified pairs. Timed paths still require STA.'},
    'CDC-003': {"name": 'Unknown clock domain',
        "purpose": 'Compare normalized origins with declared boundary clocks; review unknown or undeclared origins.'},
    'CDC-004': {"name": 'Inter-clock dependency and protection screening',
        "purpose": 'Inventory inter-clock register dependencies, classify receiving topology; fail established chain violations, review remaining protocol and physical obligations.'},
    'CDC-005': {"name": 'Candidate synchronizer depth',
        "purpose": 'Inspect direct receiving stages for adequate depth; report missing or insufficient candidate chains.'},
    'CDC-006': {"name": 'First-stage consumer screening',
        "purpose": 'Inspect first-stage consumers; fail an established unsafe tap of a receiving synchronizer.'},
    'CDC-007': {"name": 'Non-direct candidate stage path screening',
        "purpose": 'Inspect non-direct interstage dependencies; review logic or unresolved stage paths.'},
    'CDC-008': {"name": 'Multi-bit crossing screening',
        "purpose": 'Inventory multi-bit and unknown-width transfers; recognize qualified direct Gray or mailbox topology without claiming protocol proof.'},
    'CDC-009': {"name": 'Multi-bit synchronization coherency',
        "purpose": 'Inspect split launch groups and multiple-source receiving vectors; review coherence unless the entire group has qualified structural protection.'},
    'CDC-010': {"name": 'Synchronized capture control screening',
        "purpose": 'Inspect guards/selectors for synchronized capture controls; matched mailbox guards establish the observed topology, not timing.'},
    'CDC-011': {"name": 'Candidate synchronized path reconvergence',
        "purpose": 'Inspect reconvergence of synchronized paths; review independent paths whose temporal coherence is not established.'},
    'CDC-012': {"name": 'Combinational dependency before receiving stage',
        "purpose": 'Inspect combinational dependencies before receiving stages; review glitch and stability risks.'},
    'CDC-013': {"name": 'Combinational clock driver screening',
        "purpose": 'Inspect combinational clock drivers; review possible clock glitches, not physical glitch signoff.'},
    'CDC-014': {"name": 'Handshake and toggle-pulse candidates',
        "purpose": 'PASS for matched structural toggle/ACK guards; review unqualified handshakes and toggle/XOR candidates. Protocol liveness, event spacing, timing and reset recovery remain obligations.'},
    'CDC-015': {"name": 'Registered Gray encoding candidate',
        "purpose": 'PASS for recognized unit-step updates and qualified receiving chain; otherwise review. Initial alignment, reset transitions and physical skew remain obligations.'},
    'CDC-016': {"name": 'Gray pointer chains and dual-clock storage candidates',
        "purpose": 'Inspect reciprocal pointer chains and dual-clock storage associations; review FIFO ordering, full/empty and data validity.'},
    'CDC-017': {"name": 'Static signal intent',
        "purpose": 'Compare authored static intent against observed inputs; missing intent is NOT_RUN, empty intent is not applicable; invalid declarations fail.'},
    'CDC-018': {"name": 'IP boundary clock/stream intent consistency',
        "purpose": 'Compare boundary clock and stream declarations against saved Graph port facts; review unresolved or mismatched intent, not inferred external launch clocks.'},
}



@dataclass(frozen=True)
class ClockCrossing:
    """One observed launch/receive pair with known or unresolved clock intent."""

    source: str
    destination: str
    bits: frozenset[int | None]
    source_domain: tuple[str, str]
    destination_domain: tuple[str, str]
    relation: str

    @property
    def requires_synchronization_review(self) -> bool:
        """Keep timed paths separate from potentially asynchronous paths."""
        return self.relation not in {"synchronous", "opposite-edge"}


def find_crossings(design: Design, config: dict) -> list[ClockCrossing]:
    """Find inter-domain launch paths without guessing absent clock relations."""
    relations = {frozenset(r["clocks"]): r["relation"] for r in config.get("clock_relationships", [])}
    crossings = []
    for destination, dst in design.registers.items():
        for source, bits in sorted(design.launch_bits(destination).items()):
            src = design.registers[source]
            a = design.domain(src.clock, src.edge)
            b = design.domain(dst.clock, dst.edge)
            if a[0] and a == b:
                continue
            if not a[0] or not b[0]:
                # Identical observed event expressions do not create an
                # independent clock crossing, even if the origin is opaque.
                if src.clock and (src.clock, src.edge) == (dst.clock, dst.edge):
                    continue
                relation = "unresolved"
            elif a[0] == b[0]:
                relation = "opposite-edge"
            else:
                relation = relations.get(frozenset((a[0], b[0])), "unspecified")
            crossings.append(ClockCrossing(source, destination, frozenset(bits), a, b, relation))
    return crossings


# CDC-001 — clock identification
def check_clock_identification(design: Design) -> list[dict]:
    """Report incomplete event classification or unresolved clock identities."""
    return [finding("CDC-001", "REVIEW", "Clock event or normalized domain is unresolved", destination=r)
            for r in design.registers.values()
            if not r.events_complete or not design.domain(r.clock, r.edge)[0]]


# CDC-002 — relationships
def check_relationships(crossings: list[ClockCrossing]) -> list[dict]:
    """Flag observed distinct-clock pairs lacking explicit relationship intent."""
    pairs = {tuple(sorted((c.source_domain[0], c.destination_domain[0])))
             for c in crossings if c.relation == "unspecified"}
    return [dict(finding("CDC-002", "REVIEW", f"No explicit relationship: {a} / {b}"), clocks=[a, b])
            for a, b in sorted(pairs)]


# CDC-003 — domains
def check_domains(design: Design, config: dict) -> list[dict]:
    """Report unresolved or undeclared boundary clock origins."""
    declared = {d["clock"] for d in config.get("clock_domains", [])}
    return [finding("CDC-003", "REVIEW", "Unresolved or undeclared clock", destination=r)
            for r in design.registers.values() if design.origin(r.clock) not in declared]


# CDC-004 — crossings
def check_crossings(design: Design, crossings: list[ClockCrossing], protections: dict) -> list[dict]:
    """Describe observed crossing widths and separate timing from CDC obligations."""
    findings = []
    for crossing in crossings:
        src, dst = design.registers[crossing.source], design.registers[crossing.destination]
        message = ("Timing relationship requires STA; no asynchronous protection claim"
                   if not crossing.requires_synchronization_review else
                   "Synchronization or protocol protection is not proven")
        protection = protections.get((crossing.source, crossing.destination),
                                     "NOT_ESTABLISHED" if crossing.requires_synchronization_review else "TIMED_PATH")
        if protection == "BUNDLED_DATA_CANDIDATE":
            message = "Bidirectional synchronized control candidate observed; bundled-data protocol is unproven"
        elif protection == "TIMED_PATH":
            message = "Timing relationship requires STA; no asynchronous protection claim"
        elif protection == "DIRECT_CHAIN":
            message = "Direct synchronizer stages observed; physical and protocol safety not established"
        elif protection == "RESET_UNRESOLVED":
            message = "Direct synchronizer stages observed; reset compatibility is not established"
        elif protection == "RESET_MISMATCH":
            message = "Direct synchronizer stages observed with different reset domains"
        elif protection == "PRELOGIC_CHAIN":
            message = "Direct receiving stages observed after combinational launch logic; glitch/stability unresolved"
        elif protection == "FIFO_POINTER_CHAIN":
            message = "Registered Gray pointer progression and direct receiving stages observed"
        elif protection == "MAILBOX_TOPOLOGY":
            message = "Correlated toggle/acknowledge guards and direct receiving stages observed"
        elif protection == "FIFO_POINTER_CANDIDATE":
            message = "Reciprocal direct pointer chain and storage association observed; encoding and FIFO protocol unproven"
        elif protection == "FIFO_STORAGE_CANDIDATE":
            message = "Pointer-indexed dual-clock storage path observed; FIFO protocol unproven"
        item = finding("CDC-004", "REVIEW", message, src, dst)
        item["protection"] = protection
        item.update(source_domain=list(crossing.source_domain), destination_domain=list(crossing.destination_domain),
                    relation=crossing.relation,
                    launch_width=design.crossing_width(crossing.source, set(crossing.bits)),
                    launch_bits=sorted(bit for bit in crossing.bits if bit is not None))
        findings.append(item)
    return findings


# CDC-005, CDC-006, CDC-007, CDC-011, CDC-012 — synchronizer candidates
def check_synchronizer_candidates(design: Design, crossings: list[ClockCrossing]) -> tuple[dict[str, list[dict]], dict[str, set[str]], dict[tuple[str, str], str]]:
    """Screen direct scalar chains and retain only conservative control candidates."""
    depth, fanout, logic, prelogic, reconvergence = [], [], [], [], []
    synchronized_outputs: dict[str, set[str]] = defaultdict(set)
    seen_chains = set()
    protections = {}
    for crossing in crossings:
        source, ident = crossing.source, crossing.destination
        src, dst = design.registers[source], design.registers[ident]
        if not crossing.requires_synchronization_review:
            continue
        reads = design.register_reads.get(ident, {(read, None) for read in dst.reads})
        if any(source in design.frontier({(read, bit)})[0] and design.has_combination(read, bit)
               for read, bit in reads):
            prelogic.append(finding("CDC-012", "REVIEW", "Combinational dependency before receiving register", src, dst))
        width = design.crossing_width(source, set(crossing.bits))
        scalar = width == 1 and dst.scalar
        gray = (source in design.gray_encodings and width is not None and width > 1
                and design.crossing_width(ident, {None}) == width)
        if not scalar and not gray:
            continue
        clock = design.domain(dst.clock, dst.edge)
        if not clock[0]:
            continue
        consumers = design.consumers(ident)
        candidates = set()
        for consumer in consumers - {ident}:
            nxt = design.registers[consumer]
            if ((nxt.scalar if scalar else design.crossing_width(consumer, {None}) == width)
                    and design.trace_alias(nxt.direct_data) == (ident, False)
                    and design.domain(nxt.clock, nxt.edge) == clock):
                candidates.add(consumer)
        if not candidates:
            # A known asynchronous, unguarded direct scalar path with no
            # second stage is a structural violation when extraction has no
            # unresolved coverage. Unknown intent remains an obligation.
            definite = (crossing.relation == "asynchronous" and scalar and not design.limitations
                        and design.trace_alias(dst.direct_data) == (source, False)
                        and set(design.launch_bits(ident)) == {source})
            depth.append(finding("CDC-005", "FAIL" if definite else "REVIEW",
                                 "No direct second synchronization stage observed", src, dst))
        elif (consumers - candidates or len(candidates) != 1 or design.drives_output(ident)
              or design.event_consumers(ident)):
            definite = (crossing.relation == "asynchronous" and not design.limitations
                        and design.trace_alias(dst.direct_data) == (source, False)
                        and set(design.launch_bits(ident)) == {source})
            item = finding("CDC-006", "FAIL" if definite else "REVIEW",
                           "Candidate first-stage has multiple or functional consumers", src, dst)
            item["consumers"] = sorted(design.registers[e].name for e in consumers | design.event_consumers(ident))
            fanout.append(item)
        elif design.trace_alias(dst.direct_data) == (source, False) and set(design.launch_bits(ident)) == {source}:
            # Both stages must be direct and have no independent first-stage
            # consumer before their output is used as a control candidate.
            second = next(iter(candidates))
            compatible = design.same_reset(dst, design.registers[second])
            reset_a = design.domain(dst.reset, dst.reset_edge)
            nxt = design.registers[second]
            reset_b = design.domain(nxt.reset, nxt.reset_edge)
            sync_a = design.domain(dst.synchronous_reset, dst.synchronous_reset_edge)
            sync_b = design.domain(nxt.synchronous_reset, nxt.synchronous_reset_edge)
            sync_mismatch = (bool(sync_a[0] or sync_b[0]) and sync_a != sync_b)
            mismatch = dst.events_complete and nxt.events_complete and (sync_mismatch or
                (bool(reset_a[0]) and bool(reset_b[0]) and reset_a != reset_b) or
                (not dst.reset and bool(reset_b[0])) or (not nxt.reset and bool(reset_a[0])))
            protections[(source, ident)] = ("DIRECT_CHAIN" if compatible else
                                            "RESET_MISMATCH" if mismatch else "RESET_UNRESOLVED")
            if compatible and scalar and (source, ident) not in seen_chains:
                synchronized_outputs[second].add(source)
                seen_chains.add((source, ident))
        elif scalar and any(f["source"]["name"] == src.name and f["destination"]["name"] == dst.name for f in prelogic):
            second = next(iter(candidates))
            if design.same_reset(dst, design.registers[second]):
                protections[(source, ident)] = "PRELOGIC_CHAIN"
        for consumer in sorted(consumers - candidates - {ident}):
            nxt = design.registers[consumer]
            if (design.trace_alias(dst.direct_data) == (source, False)
                    and design.domain(nxt.clock, nxt.edge) == clock):
                logic.append(finding("CDC-007", "REVIEW", "Non-direct receiving-domain path after crossing", dst, nxt))
    # Propagate a recognized scalar chain through further direct stages in
    # the same clock/reset domain. The second stage is not necessarily the
    # actual control output (e.g. a three-stage synchronizer).
    changed = True
    while changed:
        changed = False
        for endpoint, dst in design.registers.items():
            previous, inverted = design.trace_alias(dst.direct_data)
            if (not dst.scalar or inverted or previous not in synchronized_outputs
                    or set(design.launch_bits(endpoint)) != {previous}):
                continue
            prior = design.registers[previous]
            clock = design.domain(dst.clock, dst.edge)
            if not clock[0] or clock != design.domain(prior.clock, prior.edge) or not design.same_reset(dst, prior):
                continue
            sources = synchronized_outputs[previous] - synchronized_outputs.get(endpoint, set())
            if sources:
                synchronized_outputs[endpoint].update(sources)
                changed = True
    groups = defaultdict(list)
    for endpoint, dst in design.registers.items():
        all_paths = set(design.launch_bits(endpoint)) & synchronized_outputs.keys()
        if len(all_paths) < 2:
            continue
        lane_groups = design.receiving_launch_groups(endpoint)
        grouped_paths = set()
        for launches, lanes in lane_groups.items():
            paths = tuple(sorted(launches & synchronized_outputs.keys()))
            if len(paths) > 1:
                groups[paths].append((dst, lanes))
                grouped_paths.add(paths)
        # A common launch reassembled from independent synchronizer paths
        # is still a coherence concern when the paths reach distinct lanes.
        for source in set().union(*(synchronized_outputs[path] for path in all_paths)):
            paths = tuple(sorted(path for path in all_paths if source in synchronized_outputs[path]))
            if len(paths) > 1 and not any(set(paths) <= set(group) for group in grouped_paths):
                lanes = set().union(*(lanes for launches, lanes in lane_groups.items() if launches & set(paths)))
                if paths not in grouped_paths:
                    groups[paths].append((dst, lanes))
                    grouped_paths.add(paths)
    for paths, receivers in sorted(groups.items()):
        launches = Counter(source for path in paths for source in synchronized_outputs[path])
        shared = sorted(design.registers[source].name for source, count in launches.items() if count > 1)
        item = finding("CDC-011", "REVIEW", "Common launch reconverges or is reassembled through multiple synchronized paths" if shared else
                       "Multiple synchronized paths meet; source correlation is unproven", destination=receivers[0][0])
        item.update(paths=[{"stage": design.registers[path].name,
                           "launches": sorted(design.registers[src].name for src in synchronized_outputs[path])}
                          for path in paths], shared_launches=shared,
                    receivers=sorted({r.name for r, _ in receivers}),
                    receiver_locations=[{"name": r.name, "file": r.file, "line": r.line,
                                         "receiving_lanes": sorted(bit for bit in lanes if bit is not None),
                                         "whole_or_unknown": None in lanes} for r, lanes in receivers])
        reconvergence.append(item)
    return {"CDC-005": depth, "CDC-006": fanout, "CDC-007": logic,
            "CDC-011": reconvergence, "CDC-012": prelogic}, dict(synchronized_outputs), protections


def _matching_chain_resets(design: Design, first: str) -> bool:
    """Check the observed unbranched receiving chain and reset values."""
    consumers = design.consumers(first)
    if len(consumers) != 1 or design.drives_output(first) or design.event_consumers(first):
        return False
    a, b = design.registers[first], design.registers[next(iter(consumers))]
    return (design.same_reset(a, b) and not a.synchronous_reset and not b.synchronous_reset
            and (not a.reset and not b.reset or a.reset_value is not None and a.reset_value == b.reset_value
                 and a.reset_guard_edge == a.reset_edge and b.reset_guard_edge == b.reset_edge))


def _mailbox_topology(design: Design, source: str, destination: str, forward: set[str], reverse: set[str],
                      synchronized: dict[str, set[str]], protections: dict) -> bool:
    """Recognize a bounded toggle mailbox with matched launch/capture guards.

    Equal guard sets alone are insufficient: request/acknowledge polarity,
    actual data writes, local reset compatibility and direct control chains
    must be observed. Independent reset epochs remain an RDC obligation.
    """
    def update(endpoint):
        """Require one full non-reset write and an explicit constant reset."""
        reg = design.registers[endpoint]
        writes = [w for w in design.register_writes.get(endpoint, ()) if not w.in_reset]
        if (len(writes) != 1 or not reg.reset or reg.reset_value is None or reg.reset_guard_edge != reg.reset_edge
                or not writes[0].full_nonblocking_write or not writes[0].guards or any(truth is None for _, truth in writes[0].guards)):
            return None
        return writes[0]

    def synchronized_control(launch, control):
        """Require the actual two-stage direct control, not an arbitrary guard."""
        first, inverted = design.trace_alias(design.registers[control].direct_data)
        return (not inverted and first in design.registers and protections.get((launch, first)) == "DIRECT_CHAIN"
                and _matching_chain_resets(design, first)
                and design.registers[launch].reset_value is not None
                and design.registers[launch].reset_value == design.registers[first].reset_value)

    launch_write, capture_write = update(source), update(destination)
    if (launch_write is None or capture_write is None
            or design.trace_alias(capture_write.direct_rhs) != (source, False)):
        return False
    for request_sync in forward:
        for ack_sync in reverse:
            for request in synchronized[request_sync] & design.toggle_registers:
                for ack in synchronized[ack_sync]:
                    if not synchronized_control(request, request_sync) or not synchronized_control(ack, ack_sync):
                        continue
                    request_write, ack_write = update(request), update(ack)
                    if request_write is None or ack_write is None:
                        continue
                    req, acknowledge = design.registers[request], design.registers[ack]
                    if (not req.scalar or not acknowledge.scalar or req.reset_value != acknowledge.reset_value
                            or not design.same_reset(req, design.registers[source])
                            or not design.same_reset(acknowledge, design.registers[destination])
                            or launch_write.guards != request_write.guards or capture_write.guards != ack_write.guards
                            or (*sorted((request, ack_sync)), "eq") not in launch_write.comparisons
                            or (*sorted((request_sync, ack)), "ne") not in capture_write.comparisons
                            or design.trace_alias(ack_write.direct_rhs) != (request_sync, False)):
                        continue
                    return True
    return False


# CDC-008, CDC-009, CDC-010, CDC-014 — multibit crossings
def check_multibit_crossings(design: Design, crossings: list[ClockCrossing],
                            synchronized: dict[str, set[str]], protections: dict) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    """Screen split buses, multi-source captures and synchronized control candidates."""
    multibit, coherency, controls, handshakes = [], [], [], []
    launch_groups: dict[tuple[str, tuple[str, str]], list[ClockCrossing]] = defaultdict(list)
    receive_groups: dict[tuple[str, tuple[str, str]], list[ClockCrossing]] = defaultdict(list)
    for crossing in crossings:
        if crossing.requires_synchronization_review:
            launch_groups[(crossing.source, crossing.destination_domain)].append(crossing)
            receive_groups[(crossing.destination, crossing.source_domain)].append(crossing)
    affected: dict[ClockCrossing, int | None] = {}
    for (source, domain), group in launch_groups.items():
        bits = {bit for crossing in group for bit in crossing.bits}
        width = design.crossing_width(source, bits)
        if width == 1:
            continue
        src = design.registers[source]
        destinations = sorted({crossing.destination for crossing in group})
        item = finding("CDC-009", "REVIEW", "Multi-bit transfer requires coherent capture; independent bit synchronization is insufficient", src)
        item.update(launch_width=width, launch_bits=sorted(bit for bit in bits if bit is not None),
                    destination_domain=list(domain), destinations=[design.registers[e].name for e in destinations],
                    obligation="Prove data stability/coherency or a suitable encoding/protocol across the receiving boundary.")
        coherency.append(item)
        affected.update({crossing: width for crossing in group})
    for (destination, domain), group in receive_groups.items():
        # Distinct scalar launch signals may form one receiving data word.
        # Do not infer this from a scalar destination (e.g. a Boolean AND).
        if design.registers[destination].scalar or len({c.source for c in group}) < 2:
            continue
        widths = [design.crossing_width(c.source, set(c.bits)) for c in group]
        width = sum(widths) if all(w is not None for w in widths) else None
        item = finding("CDC-009", "REVIEW", "Multiple launch signals contribute to a receiving vector; coherent capture is unproven", destination=design.registers[destination])
        item.update(launch_width=width, source_domain=list(domain), sources=[design.registers[c.source].name for c in group],
                    obligation="Prove that the contributing data signals form a coherent word at the receiving capture event.")
        coherency.append(item)
        for crossing in group:
            previous = affected.get(crossing, 0)
            affected[crossing] = None if previous is None or width is None else max(previous, width)
    for crossing in crossings:
        if not crossing.requires_synchronization_review:
            continue
        width = affected.get(crossing)
        source, destination = crossing.source, crossing.destination
        src, dst = design.registers[source], design.registers[destination]
        domain = crossing.destination_domain
        if crossing in affected:
            item = finding("CDC-008", "REVIEW", "Potentially asynchronous multi-bit or unknown-width transfer", src, dst)
            item.update(launch_width=width, launch_bits=sorted(bit for bit in crossing.bits if bit is not None))
            multibit.append(item)
        # Gray data transferred through a direct observed chain does not use a
        # bundled-data capture enable. Its encoding and skew remain obligations.
        if source in design.gray_encodings and protections.get((source, destination)) == "DIRECT_CHAIN":
            continue
        # Register-wide guard unions can associate a guard on an unrelated
        # assignment with the actual data transfer. Only use controls shared
        # by all observed writes whose RHS consumes this source.
        writes = [write for write in design.register_writes.get(destination, ())
                  if source in design.frontier(set(write.reads))[0]]
        control_sets = [set(design.frontier(set(write.controls))[0]) for write in writes]
        control_sources = set.intersection(*control_sets) if control_sets else set()
        forward = {control for control in control_sources & synchronized.keys()
                   if any(design.domain(design.registers[e].clock, design.registers[e].edge) == crossing.source_domain
                          for e in synchronized[control]) and domain[0]
                   and design.domain(design.registers[control].clock, design.registers[control].edge) == domain}
        item = finding("CDC-010", "REVIEW",
                       "Candidate synchronized capture control observed; data stability is unproven" if forward else
                       "No qualified synchronized capture control observed in receiving guards/selectors", src, dst)
        item.update(control_candidates=[design.registers[e].name for e in sorted(forward)],
                    obligation="Prove the capture control is synchronized and the entire data word is stable when sampled.")
        if crossing in affected:
            controls.append(item)
        # Return control is a candidate only if it guards a source update.
        # Constant reset writes are not evidence of a return protocol.
        source_writes = [write for write in design.register_writes.get(source, ()) if not write.in_reset]
        reverse_sets = [set(design.frontier(set(write.controls))[0]) for write in source_writes]
        reverse_controls = set.intersection(*reverse_sets) if reverse_sets else set()
        reverse = {control for control in reverse_controls & synchronized.keys()
                   if any(design.domain(design.registers[e].clock, design.registers[e].edge) == domain
                          for e in synchronized[control]) and crossing.source_domain[0]
                   and design.domain(design.registers[control].clock, design.registers[control].edge) == crossing.source_domain}
        if forward and reverse and writes:
            qualified = _mailbox_topology(design, source, destination, forward, reverse, synchronized, protections)
            protections[(source, destination)] = "MAILBOX_TOPOLOGY" if qualified else "BUNDLED_DATA_CANDIDATE"
            item = finding("CDC-014", "PASS" if qualified else "REVIEW", "Matched toggle/acknowledge write guards observed; protocol timing and reset recovery remain obligations" if qualified else
                           "Bidirectional synchronized control candidate around a data crossing; handshake protocol not established", src, dst)
            item["topology_qualified"] = qualified
            item.update(forward_controls=[design.registers[e].name for e in sorted(forward)],
                        return_controls=[design.registers[e].name for e in sorted(reverse)],
                        obligation="Prove request/acknowledge sequencing, data stability, reset recovery and absence of lost or duplicated transfers.")
            handshakes.append(item)
    return multibit, coherency, controls, handshakes


# CDC-014 — pulse candidates
def check_pulse_candidates(design: Design, synchronized: dict[str, set[str]]) -> list[dict]:
    """Recognize a toggle launch, synchronized stage, delayed copy and XOR decoder.

    This is a topology observation, not proof of pulse spacing, reset alignment,
    or the absence of lost events. A plain XOR of unrelated data is not enough.
    """
    findings = []
    for output, operands in sorted(design.xor_outputs.items()):
        roots = [design.trace_alias(operand) for operand in operands]
        if any(inverted for _, inverted in roots):
            continue
        for stage, delayed in ((roots[0][0], roots[1][0]), (roots[1][0], roots[0][0])):
            if stage not in synchronized or delayed not in design.registers:
                continue
            first, second = design.registers[stage], design.registers[delayed]
            clock = design.domain(first.clock, first.edge)
            if (not clock[0] or clock != design.domain(second.clock, second.edge)
                    or not design.same_reset(first, second)
                    or design.trace_alias(second.direct_data) != (stage, False)
                    or set(design.launch_bits(delayed)) != {stage}):
                continue
            for source in sorted(synchronized[stage] & design.toggle_registers):
                item = finding("CDC-014", "REVIEW", "Toggle and delayed-XOR pulse transfer candidate", design.registers[source], second)
                item.update(protocol="TOGGLE_PULSE", synchronized_stage=first.name,
                            decoder=design.names.get(output, output),
                            obligation="Prove minimum event spacing, no loss or duplication, and reset alignment across domains.")
                findings.append(item)
    return findings


# CDC-015 — gray candidates
def check_gray_candidates(design: Design, crossings: list[ClockCrossing]) -> list[dict]:
    """Report registered Gray encoding candidates, not Gray transition proof."""
    findings = []
    for crossing in crossings:
        if not crossing.requires_synchronization_review or crossing.source not in design.gray_encodings:
            continue
        src, dst = design.registers[crossing.source], design.registers[crossing.destination]
        item = finding("CDC-015", "REVIEW", "Registered binary-to-Gray encoding candidate observed", src, dst)
        item["sequence_recognized"] = crossing.source in design.gray_sequences
        item["obligation"] = ("Verify reset transitions, receiving synchronization and implementation skew constraints."
                              if item["sequence_recognized"] else "Prove one-bit transitions, valid initialization, receiving synchronization and implementation skew constraints.")
        findings.append(item)
    return findings


# CDC-016 — fifo candidates
def check_fifo_candidates(design: Design, crossings: list[ClockCrossing]) -> list[dict]:
    """Find reciprocal pointer chains and correlated dual-clock storage.

    If the encoding is opaque, require storage and a unique data-only pointer
    dependency in each direction. Neither case establishes FIFO protocol safety.
    """
    chains = defaultdict(list)
    for crossing in crossings:
        source, first = crossing.source, crossing.destination
        binary = design.gray_encodings.get(source)
        verified_encoding = bool(binary)
        a, b = crossing.source_domain, crossing.destination_domain
        if not binary:
            # Complex encoders (including reflected non-power-of-two Gray
            # counters) may have a unique local pointer dependency even when
            # the function itself is not understood. Never call this Gray proof.
            writes = [w for w in design.register_writes.get(source, ()) if w.reads]
            frontiers = [design.frontier(set(w.reads)) for w in writes]
            if frontiers and all(not inputs and len(regs) == 1 for regs, inputs in frontiers):
                pointers = {next(iter(regs)) for regs, _ in frontiers}
                if len(pointers) == 1:
                    binary = next(iter(pointers))
                    if binary == source:
                        binary = None
        if (not binary or binary not in design.registers or not a[0] or not b[0]
                or a[0] == b[0] or not crossing.requires_synchronization_review):
            continue
        dst = design.registers[first]
        width = design.crossing_width(source, {None})
        binary_reg = design.registers[binary]
        if (width is None or width < 2 or design.crossing_width(binary, {None}) != width
                or design.domain(binary_reg.clock, binary_reg.edge) != a
                or design.crossing_width(first, {None}) != width
                or design.trace_alias(dst.direct_data) != (source, False)
                or set(design.launch_bits(first)) != {source}):
            continue
        consumers = design.consumers(first)
        if len(consumers) != 1 or design.drives_output(first) or design.event_consumers(first):
            continue
        second = next(iter(consumers))
        nxt = design.registers[second]
        if (design.domain(nxt.clock, nxt.edge) != b
                or design.trace_alias(nxt.direct_data) != (first, False)
                or set(design.launch_bits(second)) != {first}
                or design.crossing_width(second, {None}) != width):
            continue
        if not design.same_reset(dst, nxt):
            continue
        chains[(a, b, width)].append((source, first, second, binary, verified_encoding))
    findings = []
    for (a, b, width), forward in sorted(chains.items()):
        if a >= b:
            continue
        for tx in sorted(forward):
            for rx in sorted(chains.get((b, a, width), ())):
                storage = []
                for write_chain, read_chain, write_domain, read_domain in ((tx, rx, a, b), (rx, tx, b, a)):
                    write_ptr, read_ptr = write_chain[3], read_chain[3]
                    for (writer, memory), indices in sorted(design.memory_write_indices.items()):
                        wr = design.registers[writer]
                        if (len(design.register_regions.get(memory, {writer: {None}})) != 1
                                or memory in design.links
                                or design.domain(wr.clock, wr.edge) != write_domain
                                or write_ptr not in design.frontier(indices)[0]):
                            continue
                        for (reader, read_memory), read_indices in sorted(design.memory_read_indices.items()):
                            rd = design.registers[reader]
                            if (read_memory == memory and design.domain(rd.clock, rd.edge) == read_domain
                                    and read_ptr in design.frontier(read_indices)[0]
                                    and writer in design.launch_bits(reader)):
                                storage.append({"memory": design.names.get(memory, memory),
                                                "writer": wr.name, "reader": rd.name,
                                                "write_pointer": design.registers[write_ptr].name,
                                                "read_pointer": design.registers[read_ptr].name})
                encoding_recognized = tx[4] and rx[4]
                if not storage and not encoding_recognized:
                    continue
                item = finding("CDC-016", "REVIEW",
                               "Reciprocal pointer chains and pointer-indexed dual-clock storage observed; FIFO protocol not established" if storage else
                               "Reciprocal Gray-coded register chains observed; FIFO storage not established",
                               design.registers[tx[0]], design.registers[rx[0]])
                item.update(pointer_width=width, domains=[list(a), list(b)],
                            classification="DUAL_CLOCK_STORAGE_CANDIDATE" if storage else "RECIPROCAL_GRAY_ONLY",
                            storage=storage, encoding_recognized=encoding_recognized,
                            pointer_sequences_recognized=tx[0] in design.gray_sequences and rx[0] in design.gray_sequences,
                            forward_chain=[design.registers[e].name for e in tx[:3]],
                            reverse_chain=[design.registers[e].name for e in rx[:3]],
                            obligation="Establish encoding, pointer progression, storage, full/empty behavior, data ordering, reset recovery and skew constraints.")
                findings.append(item)
    return findings


def parse_static_intent(text: str, top: str) -> dict[str, tuple[str, ...]]:
    """Read the literal, top-only Accellera 1.0 static-port subset without Tcl evaluation.

    Reject unsupported commands/options instead of silently ignoring intent.
    Only simple identifiers, literal clock lists and line continuations are accepted.
    """
    name = r"[A-Za-z_][A-Za-z0-9_]*"
    module = re.compile(rf"accellera_cdc::set_module\s+-name\s+({name})")
    port = re.compile(rf"accellera_cdc::set_port\s+-name\s+({name})\s+-direction\s+input\s+(?:-type\s+data\s+)?-cdc_static\s+({name}|\{{(?:{name})(?:\s+{name})*\}})")
    declared = False
    result = {}
    for line in re.sub(r"\\\r?\n", " ", text).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = module.fullmatch(line)
        if match and not declared and match[1] == top:
            declared = True
            continue
        match = port.fullmatch(line)
        if not declared or not match or match[1] in result:
            raise ValueError(f"Unsupported, duplicate or wrong-module static intent: {line}")
        clocks = tuple(match[2].strip("{}").split())
        if len(set(clocks)) != len(clocks):
            raise ValueError(f"Duplicate static intent clock for {match[1]}")
        result[match[1]] = clocks
    if not declared:
        raise ValueError(f"Static intent must declare the elaborated module {top}")
    return result


# CDC-017 — static intent
def check_static_intent(design: Design, config: dict, intent: dict[str, tuple[str, ...]] | None) -> list[dict] | None:
    """Check literal port/clock references and retain unproven static obligations."""
    if intent is None:
        return None
    inputs = {name: signal for signal, name in design.inputs.items()}
    domains = {d["clock"] for d in config.get("clock_domains", [])}
    resets = {d.get("reset") for d in config.get("clock_domains", [])}
    findings = []
    for port, clocks in sorted(intent.items()):
        invalid = sorted(set(clocks) - (domains & inputs.keys()))
        if port not in inputs or port in domains or port in resets or invalid:
            item = finding("CDC-017", "FAIL", "Static intent does not reference a data input and declared boundary clocks")
            item.update(port=port, clocks=list(clocks), invalid_clocks=invalid)
        else:
            receivers = [reg.name for endpoint, reg in design.registers.items()
                         if inputs[port] in design.frontier(design.register_reads.get(endpoint,
                             {(signal, None) for signal in reg.reads}))[1]]
            item = finding("CDC-017", "REVIEW", "Declared pseudo-static input intent is not proven; crossings are not suppressed")
            item.update(port=port, clocks=list(clocks), receivers=sorted(receivers),
                        obligation="Prove that every declared receiving clock is safely gated whenever the input can change, including reset and mode transitions.")
        findings.append(item)
    return findings

# CDC-013 — combinational clock drivers
def check_clock_glitch(design: Design, config: dict) -> list[dict]:
    """Group observed combinational clock paths and expose their drivers (Annex A.6)."""
    return event_logic_findings(design, config)


# CDC-018 — boundary
def check_boundary(config: dict, ports: tuple[dict, ...] | None) -> list[dict] | None:
    """Compare authored clock/stream intent with saved Graph boundary facts.

    First/last-FF observations do not establish an external launch domain.
    Disagreement may be an intentional crossing and therefore requires review.
    """
    if ports is None:
        return None
    findings = [dict(finding("CDC-018", "REVIEW", str(issue)), port=issue.signal)
                for issue in reconcile_domains(config.get("clock_domains", []), ports)
                if issue.code in {"INVALID_CLOCK_INPUT", "CLOCK_RESET_CONFLICT", "UNCONFIGURED_CLOCK", "AMBIGUOUS_EDGE"}]
    boundary = {p["name"]: p for p in ports}
    associated = dict(config.get("input_clock_domains", {}))
    covered = set(associated)
    for name, binding in sorted(config.get("verification_interfaces", {}).items()):
        clock = binding["clock"]
        clock_port = boundary.get(clock, {})
        expected = clock if clock_port.get("direction") == "input" else clock_port.get("io_clock_output_source", "")
        if not expected:
            findings.append(dict(finding("CDC-018", "REVIEW", f"{name}: stream clock {clock} has no resolved boundary origin"), port=clock))
        pins = [(binding["valid"], binding["direction"]),
                *((pin, binding["direction"]) for pin in binding["fields"].values())]
        if binding.get("ready"):
            pins.append((binding["ready"], "output" if binding["direction"] == "input" else "input"))
        covered.update(pin for pin, direction in pins if direction == "input")
        for pin, direction in pins:
            port = boundary.get(pin, {})
            if port.get("direction") != direction:
                findings.append(dict(finding("CDC-018", "REVIEW", f"{name}: {pin} missing or not an observed {direction} port"), port=pin))
                continue
            observed = set(port.get("io_clock_sources", ()))
            if not expected or not port.get("io_clock_complete") or observed != {expected}:
                item = finding("CDC-018", "REVIEW", f"{name}: {pin} stream clock intent does not match a complete observed FF frontier")
                item.update(expected_clock=expected, observed_clocks=sorted(observed), port=pin)
                findings.append(item)
    for pin, expected in sorted(associated.items()):
        port = boundary.get(pin, {})
        observed = set(port.get("io_clock_sources", ()))
        if port.get("direction") != "input" or not port.get("io_clock_complete") or observed != {expected}:
            findings.append(dict(finding("CDC-018", "REVIEW", "Authored input launch clock does not match a complete observed receiving frontier; verify crossing protection"),
                                 port=pin, expected_clock=expected, observed_clocks=sorted(observed),
                                 obligation="Verify the external launch clock and any required synchronization at the IP boundary."))
    events = {d.get(key) for d in config.get("clock_domains", ()) for key in ("clock", "reset")}
    for pin, port in sorted(boundary.items()):
        if (pin in covered or pin in events or port.get("direction") != "input"
                or port.get("role") in {"clock-candidate", "reset-candidate"}
                or not port.get("io_clock_sources") or port.get("io_data_sink") != "observed"):
            continue
        findings.append(dict(finding("CDC-018", "REVIEW", "Observed input capture has no external launch-clock intent"),
                             port=pin, observed_clocks=sorted(port["io_clock_sources"]),
                             obligation="Declare input_clock_domains or a stream association; receiving clocks are not proof of launch clocks."))
    return findings


def run_checks(design: Design, config: dict, ports: tuple[dict, ...] | None = None,
               static_intent: dict[str, tuple[str, ...]] | None = None) -> dict:
    """Execute supported checks explicitly and expose remaining coverage gaps."""
    crossings = find_crossings(design, config)
    synchronizer_checks, synchronized, protections = check_synchronizer_candidates(design, crossings)
    multibit, coherency, controls, handshakes = check_multibit_crossings(design, crossings, synchronized, protections)
    # A bundled-data candidate does not require independent per-bit FF chains.
    # Its crossing remains recorded and its protocol remains a REVIEW obligation.
    synchronizer_checks["CDC-005"] = [item for item in synchronizer_checks["CDC-005"]
                                    if not any(item["source"] == candidate["source"]
                                               and item["destination"] == candidate["destination"]
                                               for candidate in handshakes)]
    fifo = check_fifo_candidates(design, crossings)
    # Match the endpoint names emitted by the FIFO rule to unique register IDs.
    # Multiple-writer/ambiguous names cannot qualify a crossing association.
    by_name = defaultdict(list)
    for endpoint, reg in design.registers.items():
        by_name[reg.name].append(endpoint)
    for candidate in fifo:
        if not candidate["storage"]:
            continue
        for chain in (candidate["forward_chain"], candidate["reverse_chain"]):
            if all(len(by_name[name]) == 1 for name in chain[:2]):
                pair = tuple(by_name[name][0] for name in chain[:2])
                if (candidate["pointer_sequences_recognized"] and protections.get(pair) == "DIRECT_CHAIN"
                        and _matching_chain_resets(design, pair[1])):
                    protections[pair] = "FIFO_POINTER_CHAIN"
                else:
                    protections.setdefault(pair, "FIFO_POINTER_CANDIDATE")
        for storage in candidate["storage"]:
            if all(len(by_name[storage[key]]) == 1 for key in ("writer", "reader")):
                pair = tuple(by_name[storage[key]][0] for key in ("writer", "reader"))
                protections.setdefault(pair, "FIFO_STORAGE_CANDIDATE")
    local_relationships = bool(crossings) and all(c.relation in {"synchronous", "asynchronous", "opposite-edge"} for c in crossings)
    clock_identification = check_clock_identification(design)
    unknown_clocks = check_domains(design, config)
    observed_clock_scope = "OBSERVED_REGISTER_CLOCK_EVENTS" if design.registers else ""
    checks = {
        "CDC-001": (RULES["CDC-001"]["name"], clock_identification, "PARTIAL", observed_clock_scope),
        "CDC-002": (RULES["CDC-002"]["name"], check_relationships(crossings), "PARTIAL",
                    "OBSERVED_CROSSING_PAIRS" if local_relationships else ""),
        "CDC-003": (RULES["CDC-003"]["name"], unknown_clocks, "PARTIAL", observed_clock_scope),
        "CDC-004": (RULES["CDC-004"]["name"], check_crossings(design, crossings, protections)),
        "CDC-005": (RULES["CDC-005"]["name"], synchronizer_checks["CDC-005"]),
        "CDC-006": (RULES["CDC-006"]["name"], synchronizer_checks["CDC-006"]),
        "CDC-007": (RULES["CDC-007"]["name"], synchronizer_checks["CDC-007"]),
        "CDC-008": (RULES["CDC-008"]["name"], multibit),
        "CDC-009": (RULES["CDC-009"]["name"], coherency),
        "CDC-010": (RULES["CDC-010"]["name"], controls),
        "CDC-011": (RULES["CDC-011"]["name"], synchronizer_checks["CDC-011"]),
        "CDC-012": (RULES["CDC-012"]["name"], synchronizer_checks["CDC-012"]),
        "CDC-013": (RULES["CDC-013"]["name"], check_clock_glitch(design, config)),
        "CDC-014": (RULES["CDC-014"]["name"], handshakes + check_pulse_candidates(design, synchronized)),
        "CDC-015": (RULES["CDC-015"]["name"], check_gray_candidates(design, crossings)),
        "CDC-016": (RULES["CDC-016"]["name"], fifo),
        "CDC-017": (RULES["CDC-017"]["name"], check_static_intent(design, config, static_intent),
                    "NOT_RUN" if static_intent is None else "NOT_APPLICABLE" if not static_intent else "PARTIAL",
                    "EMPTY_STATIC_INTENT" if static_intent == {} else ""),
        "CDC-018": (RULES["CDC-018"]["name"], check_boundary(config, ports)),
    }
    # CDC-004 — crossing assessment. A crossing assessment is local, independent of global coverage and
    # protocol/physical obligations. The check inventory is retained unchanged.
    violations = {(f["source"]["name"], f["destination"]["name"])
                  for items in synchronizer_checks.values() for f in items
                  if f["status"] == "FAIL" and "source" in f and "destination" in f}
    assessments = checks["CDC-004"][1]
    for crossing, item in zip(crossings, assessments):
        src, dst = design.registers[crossing.source], design.registers[crossing.destination]
        pair = (src.name, dst.name)
        protection = item["protection"]
        status, reason, scope = "REVIEW", item["message"], "OBSERVED_CROSSING"
        obligation = "Resolve the remaining structural or protocol obligation"
        if pair in violations and len(by_name[src.name]) == len(by_name[dst.name]) == 1:
            status, reason = "FAIL", "A structural synchronizer violation was established by CDC-005/006"
            obligation = "Correct the structural violation"
        elif protection == "MAILBOX_TOPOLOGY":
            status, scope = "PASS", "OBSERVED_TOGGLE_MAILBOX_TOPOLOGY"
            reason = "Matched request/acknowledge guards, correlated data writes and direct control chains observed"
            obligation = "Verify bundled-data timing, protocol liveness and reset recovery"
        elif protection == "FIFO_POINTER_CHAIN" or (protection == "DIRECT_CHAIN" and crossing.source in design.gray_sequences
                                                     and _matching_chain_resets(design, crossing.destination)):
            status, scope = "PASS", "OBSERVED_REGISTERED_GRAY_SEQUENCE_AND_CHAIN"
            reason = "Registered unit-step Gray sequence and direct vector receiving chain observed"
            obligation = "Verify reset recovery, physical skew, and FIFO protocol when applicable"
        elif (protection == "DIRECT_CHAIN" and src.scalar and dst.scalar
              and item["launch_width"] == 1 and len(by_name[src.name]) == len(by_name[dst.name]) == 1
              and _matching_chain_resets(design, crossing.destination)):
            status, reason, scope = "PASS", "Observed direct scalar two-stage topology, matching resets and no observed first-stage tap", "OBSERVED_SCALAR_SYNCHRONIZER_TOPOLOGY"
            obligation = "Confirm clock intent, pulse stability, reset behavior and physical implementation"
        elif protection == "FIFO_STORAGE_CANDIDATE":
            obligation = "Verify full/empty, data validity at capture, ordering, and reset recovery"
        elif protection == "PRELOGIC_CHAIN":
            obligation = "Verify glitch-free launch or register the combined control in its source domain"
        item.update(assessment=status, assessment_reason=reason, assessment_scope=scope,
                    assessment_obligation=obligation)
    # CDC-008/009/010: reuse the exact qualified crossing observations. A
    # structural PASS here is not a temporal claim; CDC-004/014/015 retain
    # the protocol, reset and physical obligations. Never close a grouped
    # coherency finding from a single protected member of the group.
    qualified = {(c.source, c.destination) for c, item in zip(crossings, assessments, strict=True)
                 if item["assessment"] == "PASS" and item["assessment_scope"] in {
                     "OBSERVED_TOGGLE_MAILBOX_TOPOLOGY", "OBSERVED_REGISTERED_GRAY_SEQUENCE_AND_CHAIN"}}
    for item in multibit + controls:
        sources = by_name[item["source"]["name"]]
        destinations = by_name[item["destination"]["name"]]
        if len(sources) == len(destinations) == 1 and (sources[0], destinations[0]) in qualified:
            if item["check"] == "CDC-010" and protections.get((sources[0], destinations[0])) != "MAILBOX_TOPOLOGY":
                continue
            item.update(status="PASS", message="Qualified observed structural protection; temporal obligations remain in CDC-004/014/015")
            item.pop("obligation", None)
    for item in coherency:
        if "source" not in item or "destinations" not in item:
            continue
        sources = by_name[item["source"]["name"]]
        destinations = [by_name[name] for name in item["destinations"]]
        if len(sources) == 1 and destinations and all(len(group) == 1 and (sources[0], group[0]) in qualified for group in destinations):
            # Multiple independent captures of a word still need a separate
            # coherence argument; close only a single receiving endpoint.
            if len(destinations) == 1 and not any(other is not item and "sources" in other
                                                 and other["destination"]["name"] == item["destinations"][0]
                                                 for other in coherency):
                item.update(status="PASS", message="Single receiving endpoint with qualified structural protection; see CDC-004/014/015 for residual obligations")
                item.pop("obligation", None)
    # CDC-015: distinguish established unit-step source updates and a qualified
    # receiving chain from an encoding candidate. Reset transitions, initial
    # code alignment and physical skew are separate, still-open obligations.
    for item in checks["CDC-015"][1]:
        sources = by_name[item["source"]["name"]]
        destinations = by_name[item["destination"]["name"]]
        if (item["sequence_recognized"] and len(sources) == len(destinations) == 1
                and (sources[0], destinations[0]) in qualified
                and protections.get((sources[0], destinations[0])) in {"DIRECT_CHAIN", "FIFO_POINTER_CHAIN"}):
            item.update(status="PASS", message="Observed registered unit-step Gray updates and qualified receiving chain",
                        obligation="Verify initial Gray/binary alignment, reset transitions, physical skew and sampling constraints.")
    # Build the rule result only after the actual local decisions.
    result = analyze_result(checks, design.limitations)
    result["clock_domains"] = sorted({design.domain(r.clock, r.edge) for r in design.registers.values()
                                      if design.domain(r.clock, r.edge)[0]})
    result["crossing_count"] = len(crossings)
    result["assessment_counts"] = {status: sum(item["assessment"] == status for item in assessments)
                                   for status in ("PASS", "FAIL", "REVIEW")}
    result["protection_counts"] = dict(sorted(Counter(
        item["protection"] for item in checks["CDC-004"][1]).items()))
    add_source_trace(design, result, "cdc", [(item, crossing.source, crossing.destination)
                     for crossing, item in zip(crossings, assessments, strict=True)])
    return result
