"""Elaborated crossing design and conservative dependency queries."""
from collections import defaultdict, deque
from dataclasses import dataclass, field
import re

# None denotes the complete signal (or an unresolved selection).
BitRef = tuple[str, int | None]
Guard = tuple[object, bool | None]
MAX_PACKED_WIDTH = 256


@dataclass(frozen=True)
class SourceLocation:
    """An original Slang source location; absent end positions are not inferred."""

    file: str
    line: int
    end_line: int | None
    column: int | None
    end_column: int | None
    role: str

    @classmethod
    def from_node(cls, node: object, role: str):
        """Read an AST span or a single source position without guessing ranges."""
        if not isinstance(node, dict):
            return None
        file = node.get("source_file_start") or node.get("source_file")
        line = node.get("source_line_start") or node.get("source_line")
        if not isinstance(file, str) or not file or not isinstance(line, int) or line < 1:
            return None
        end_line = node.get("source_line_end")
        same_file = node.get("source_file_end") == file
        end = end_line if same_file and isinstance(end_line, int) and end_line >= line else None
        return cls(file, line, end, node.get("source_column_start") or node.get("source_column"),
                   node.get("source_column_end") if end is not None else None, role)

    def as_dict(self, signal: str) -> dict:
        """Keep the original path and coordinates for offline inspection."""
        return {"signal": signal, "role": self.role, "file": self.file, "line": self.line,
                "end_line": self.end_line, "column": self.column, "end_column": self.end_column}


@dataclass(frozen=True)
class Register:
    """One signal written by an edge-triggered process."""

    name: str
    clock: str
    reset: str
    edge: str
    reset_edge: str
    file: str
    line: int
    reads: frozenset[str]
    scalar: bool = False
    direct_data: str = ""
    reset_guard_edge: str = ""
    reset_value: int | None = None
    release_value: int | None = None
    events_complete: bool = True
    synchronous_reset: str = ""
    synchronous_reset_edge: str = ""


@dataclass(frozen=True)
class DataWrite:
    """One observed register write and its explicit simple guard conditions."""

    reads: frozenset[BitRef]
    conditions: tuple[tuple[str, int], ...]
    controls: frozenset[BitRef] = frozenset()
    guards: tuple[tuple[str, bool | None], ...] = ()
    comparisons: frozenset[tuple[str, str, str]] = frozenset()
    direct_rhs: str = ""
    in_reset: bool = False
    full_nonblocking_write: bool = False


@dataclass
class Design:
    """Signal dependencies and explicitly recorded analysis limitations."""

    registers: dict[str, Register] = field(default_factory=dict)
    links: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    aliases: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    inverted: set[tuple[str, str]] = field(default_factory=set)
    combinational: set[str] = field(default_factory=set)
    combinational_regions: set[BitRef] = field(default_factory=set)
    names: dict[str, str] = field(default_factory=dict)
    inputs: dict[str, str] = field(default_factory=dict)
    outputs: set[str] = field(default_factory=set)
    types: dict[str, str] = field(default_factory=dict)
    limitations: set[str] = field(default_factory=set)
    bit_links: dict[str, dict[int | None, set[BitRef]]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(set)))
    register_regions: dict[str, dict[str, set[int | None]]] = field(
        default_factory=lambda: defaultdict(dict))
    register_reads: dict[str, set[BitRef]] = field(default_factory=dict)
    register_lane_reads: dict[str, dict[int | None, set[BitRef]]] = field(default_factory=dict)
    register_controls: dict[str, set[BitRef]] = field(default_factory=dict)
    register_writes: dict[str, list[DataWrite]] = field(default_factory=dict)
    gray_encodings: dict[str, str] = field(default_factory=dict)
    gray_sequences: set[str] = field(default_factory=set)
    event_wires: dict[BitRef, BitRef] = field(default_factory=dict)
    ambiguous_event_wires: set[str] = field(default_factory=set)
    connected_regions: dict[str, set[int | None]] = field(default_factory=lambda: defaultdict(set))
    reset_shifts: dict[str, tuple[int, tuple[int, ...]]] = field(default_factory=dict)
    toggle_registers: set[str] = field(default_factory=set)
    xor_outputs: dict[str, tuple[str, str]] = field(default_factory=dict)
    event_logic: dict[str, str] = field(default_factory=dict)
    event_muxes: dict[str, tuple[str, int, str, str]] = field(default_factory=dict)
    mode_event_wires: dict[str, str] = field(default_factory=dict)
    memory_signals: set[str] = field(default_factory=set)
    memory_write_indices: dict[tuple[str, str], set[BitRef]] = field(default_factory=dict)
    memory_read_indices: dict[tuple[str, str], set[BitRef]] = field(default_factory=dict)
    combinational_memory_reads: dict[tuple[str, str], set[BitRef]] = field(default_factory=dict)
    boundary_names: dict[str, str] = field(default_factory=dict)
    source_locations: dict[str, set[SourceLocation]] = field(default_factory=lambda: defaultdict(set))

    def locate(self, signal: str, node: object, role: str) -> None:
        """Record source evidence under the elaborated identity, not a textual name."""
        location = SourceLocation.from_node(node, role)
        if signal and location is not None:
            self.source_locations[signal].add(location)

    def dependency_paths(self, sources: set[str], destination: str) -> dict[str, list[str]]:
        """Find the first lane-aware witness for each source in one receiving cone.

        Use the same deterministic BFS and visited frontier as an individual
        query. No alternate routes are enumerated and no path is guessed.
        """
        remaining = set(sources)
        paths = {source: [] for source in sources}
        reg = self.registers[destination]
        reads = self.register_reads.get(destination, {(read, None) for read in reg.reads})
        pending = deque(sorted(reads, key=lambda ref: (ref[0], str(ref[1]))))
        parent = {ref: None for ref in pending}
        while pending and remaining:
            ref = pending.popleft()
            signal, bit = ref
            regions = self.register_regions.get(signal)
            if regions is None:
                hits = {signal} & remaining
            else:
                hits = {source for source, written in regions.items() if source in remaining
                        and (bit is None or None in written or bit in written)}
            for source in hits:
                path = [source]
                cursor = ref
                while parent[cursor] is not None:
                    cursor = parent[cursor]
                    path.append(cursor[0])
                paths[source] = path + [destination]
            remaining.difference_update(hits)
            lanes = self.bit_links.get(signal)
            if lanes is None:
                incoming = {(entry, None) for entry in self.links.get(signal, ())}
            elif bit is None:
                incoming = {entry for dependencies in lanes.values() for entry in dependencies}
            else:
                incoming = set(lanes.get(None, ())) | set(lanes.get(bit, ()))
            for entry in sorted(incoming, key=lambda item: (item[0], str(item[1]))):
                if entry not in parent:
                    parent[entry] = ref
                    pending.append(entry)
        return paths

    def dependency_path(self, source: str, destination: str) -> list[str]:
        """Return one observed witness, retaining the original single-source API."""
        return self.dependency_paths({source}, destination)[source]

    def event_root(self, signal: str) -> tuple[str, int | None, bool]:
        """Follow exact wiring and selected stable-mode event muxes to a unique root."""
        bit = None
        inverted = False
        seen: set[BitRef] = set()
        while signal and (signal, bit) not in seen:
            seen.add((signal, bit))
            if signal in self.ambiguous_event_wires:
                break
            if signal in self.inputs or signal in self.registers:
                if signal in self.links or len(self.register_regions.get(signal, {})) > 1:
                    break
                indices = _packed_indices(self.types.get(signal))
                if bit is None and (indices is None or len(indices) == 1):
                    return signal, bit, inverted
                if bit is not None and indices is not None and bit in indices:
                    regions = self.register_regions.get(signal)
                    if regions is None or bit in regions.get(signal, ()) or None in regions.get(signal, ()):
                        return signal, None if len(indices) == 1 else bit, inverted
                break
            if bit is None and signal in self.mode_event_wires:
                signal = self.mode_event_wires[signal]
                continue
            sources = self.aliases.get(signal, set())
            if len(sources) == 1 and self.links.get(signal) == sources:
                source = next(iter(sources))
                indices = _packed_indices(self.types.get(signal))
                source_indices = _packed_indices(self.types.get(source))
                if (source and bit is None and (indices is None or len(indices) == 1)
                        and (source_indices is None or len(source_indices) == 1)):
                    inverted ^= (signal, source) in self.inverted
                    signal = source
                    continue
            lane = self.event_wires.get((signal, bit))
            if lane is None and bit is None:
                indices = _packed_indices(self.types.get(signal))
                if indices is not None and len(indices) == 1:
                    lane = self.event_wires.get((signal, indices[0]))
            if lane is None:
                break
            signal, bit = lane
        return "", None, False

    def same_reset(self, first: Register, second: Register) -> bool:
        """Require complete matching reset domains, or two observed resetless stages."""
        if not (first.events_complete and second.events_complete):
            return False
        if not first.reset and not second.reset:
            if not first.synchronous_reset and not second.synchronous_reset:
                return True
            domain = self.domain(first.synchronous_reset, first.synchronous_reset_edge)
            return bool(domain[0]) and domain == self.domain(second.synchronous_reset, second.synchronous_reset_edge)
        domain = self.domain(first.reset, first.reset_edge)
        return bool(domain[0]) and domain == self.domain(second.reset, second.reset_edge)

    def trace_alias(self, signal: str) -> tuple[str, bool]:
        """Follow only unique transparent or scalar-inverting drivers."""
        seen = set()
        inverted = False
        while signal and signal not in seen:
            if signal in self.ambiguous_event_wires:
                return "", False
            if signal in self.inputs or signal in self.registers:
                if signal in self.links or len(self.register_regions.get(signal, {})) > 1:
                    return "", False
                return signal, inverted
            seen.add(signal)
            sources = self.aliases.get(signal, set())
            if len(sources) != 1 or self.links.get(signal, set()) != sources:
                return "", False
            source = next(iter(sources))
            inverted ^= (signal, source) in self.inverted
            signal = source
        return "", False

    def origin(self, signal: str) -> str:
        """Resolve an unambiguous chain to a named boundary input."""
        source, bit, _ = self.event_root(signal)
        return self.inputs.get(source, "") if bit is None else ""

    def domain(self, signal: str, edge: str) -> tuple[str, str]:
        """Normalize edge polarity relative to a proven source signal."""
        source, bit, inverted = self.event_root(signal)
        if not source or edge not in {"posedge", "negedge"}:
            return "", ""
        # A known multi-bit event expression is not a proven scalar domain.
        if bit is None and source in self.types and not _scalar(self.types[source]):
            return "", ""
        if inverted:
            edge = "negedge" if edge == "posedge" else "posedge"
        name = self.inputs.get(source, self.names.get(source, source))
        return (f"{name}[{bit}]" if bit is not None else name), edge

    def has_combination(self, signal: str, bit: int | None = None) -> bool:
        """Find non-transparent combinational drivers on the selected data lanes."""
        pending = [(signal, bit)]
        seen: set[BitRef] = set()
        while pending:
            current, lane = pending.pop()
            if not current or (current, lane) in seen:
                continue
            seen.add((current, lane))
            if current in self.combinational:
                if current not in self.bit_links or lane is None or (current, None) in self.combinational_regions or (current, lane) in self.combinational_regions:
                    return True
            lanes = self.bit_links.get(current)
            if lanes is not None:
                if lane is None:
                    for sources in lanes.values():
                        pending.extend(sources)
                else:
                    pending.extend(lanes.get(None, ()))
                    pending.extend(lanes.get(lane, ()))
            elif current not in self.registers:
                pending.extend((source, None) for source in self.links.get(current, ()))
        return False

    def consumers(self, signal: str) -> set[str]:
        """Find data consumers through combinational dependencies."""
        return {ident for ident in self.registers if signal in self.launch_bits(ident)}

    def event_consumers(self, signal: str) -> set[str]:
        """Find clock or reset consumers of a sequential launch signal."""
        return {ident for ident, reg in self.registers.items()
                if signal in self.sources(frozenset({reg.clock, reg.reset, reg.synchronous_reset}))}

    def drives_output(self, signal: str) -> bool:
        """Report observed direct or combinational paths to boundary outputs."""
        return any(signal in self.sources(frozenset({output})) for output in self.outputs)

    def frontier(self, reads: set[BitRef]) -> tuple[dict[str, set[int | None]], set[str]]:
        """Resolve register and input frontiers, preserving known packed selections.

        An unknown selection reaches all observed lanes. An exact selection
        reaches only its lane and whole-signal drivers. Mixed drivers remain
        conservative; their ambiguity is diagnosed during extraction.
        """
        # Schedule each lane only once. Dense muxes can have many identical
        # incoming edges; do not materialize duplicate work in the queue.
        pending = set(reads)
        seen = set(pending)
        expanded_whole = set()
        expanded_common = set()
        found: dict[str, set[int | None]] = defaultdict(set)
        inputs = set()
        while pending:
            signal, bit = pending.pop()
            if not signal:
                continue
            regions = self.register_regions.get(signal)
            if regions is not None:
                for endpoint, written in regions.items():
                    if bit is None:
                        found[endpoint].update(written)
                    elif bit in written or None in written:
                        found[endpoint].add(bit)
            elif signal in self.registers:
                # Explicitly authored signal-level designs have no lane inventory.
                found[signal].add(bit)
            if signal in self.inputs:
                inputs.add(signal)
            # A whole-signal traversal already includes every incoming lane.
            # Still record the exact launch lane above, even when its incoming
            # edges have already been visited (unknown and exact are distinct).
            if signal in expanded_whole:
                continue
            lanes = self.bit_links.get(signal)
            if lanes is None:
                expanded_whole.add(signal)
                incoming = ({(source, None) for source in self.links.get(signal, ())},)
            elif bit is None:
                expanded_whole.add(signal)
                incoming = lanes.values()
            elif signal in expanded_common:
                incoming = (lanes.get(bit, set()),)
            else:
                expanded_common.add(signal)
                incoming = (lanes.get(None, set()), lanes.get(bit, set()))
            for sources in incoming:
                unseen = sources - seen
                pending.update(unseen)
                seen.update(unseen)
        return dict(found), inputs

    def sources(self, reads: frozenset[str]) -> set[str]:
        """Trace whole-signal queries to all observed sequential launch endpoints."""
        return set(self.frontier({(signal, None) for signal in reads})[0])

    def launch_bits(self, endpoint: str) -> dict[str, set[int | None]]:
        """Trace the actual data/control reads of one receiving register endpoint."""
        reads = self.register_reads.get(endpoint)
        if reads is None:
            reads = {(signal, None) for signal in self.registers[endpoint].reads}
        return self.frontier(reads)[0]

    def receiving_launch_groups(self, endpoint: str) -> dict[frozenset[str], set[int | None]]:
        """Group actual launch frontiers per receiving lane, retaining opaque writes.

        A whole-signal write may affect every observed lane. It cannot be used
        to rule out reconvergence. An authored signal-level design without
        lane information conservatively has one unknown receiving region.
        """
        regions = self.register_lane_reads.get(endpoint)
        if not regions:
            return {frozenset(self.launch_bits(endpoint)): {None}}
        # Reachability distributes over a union of seeds. Resolve the common
        # opaque writes once and group identical lane-specific seed sets.
        whole = regions.get(None, set())
        common = set(self.frontier(whole)[0]) if whole else set()
        groups: dict[frozenset[BitRef], set[int | None]] = defaultdict(set)
        for lane, reads in regions.items():
            groups[frozenset(reads - whole)].add(lane)
        result: dict[frozenset[str], set[int | None]] = defaultdict(set)
        for seeds, lanes in groups.items():
            launches = common | set(self.frontier(seeds)[0]) if seeds else common
            result[frozenset(launches)].update(lanes)
        return dict(result)

    def control_frontier(self, endpoint: str) -> tuple[dict[str, set[int | None]], set[str]]:
        """Resolve observed procedural guards and selectors of receiving writes."""
        return self.frontier(self.register_controls.get(endpoint, set()))

    def crossing_width(self, endpoint: str, bits: set[int | None]) -> int | None:
        """Return an exact observed launch width, or None for an opaque vector."""
        if None not in bits:
            return len(bits)
        if self.registers[endpoint].scalar:
            return 1
        signal = endpoint.split("@", 1)[0]
        indices = _packed_indices(self.types.get(signal))
        return len(indices) if indices is not None else None



def _scalar(type_name: object) -> bool:
    """Recognize explicit one-bit integral types, not opaque typedefs."""
    return isinstance(type_name, str) and bool(re.fullmatch(
        r"(?:logic|bit|reg)(?: signed| unsigned)?(?:\[(-?\d+):\1\])?", type_name))



def _packed_indices(type_name: object) -> tuple[int | None, ...] | None:
    """Recognize bounded, one-dimensional packed integral types in MSB order."""
    if not isinstance(type_name, str):
        return None
    match = re.fullmatch(r"(?:logic|bit|reg)(?: signed| unsigned)?(?:\[(-?\d+):(-?\d+)\])?", type_name)
    if not match:
        return None
    if match[1] is None:
        return (None,)
    left, right = int(match[1]), int(match[2])
    if abs(left - right) + 1 > MAX_PACKED_WIDTH:
        return None
    step = 1 if left <= right else -1
    return tuple(range(left, right + step, step))
