"""Trace elaborated boundary data to the nearest sequential register frontier.

This is a *structural* signal-dependency analysis, not a timing simulator:
combinational assignments and instance ports carry data dependencies, while
sequential assignments terminate paths at their first register. Clock identity
is propagated only through transparent wiring, never through arbitrary logic.
"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Mapping

from .analysis import (_conditional_guards, _direct_signal, _edge_events,
                       _nodes, _scope_members, _symbol, _process_reads)


def _signals(expr: object) -> set[str]:
    """Collect every named signal used by an elaborated expression."""
    return {ident for item in _nodes(expr) if item.get("kind") == "NamedValue"
            if (ident := _symbol(item))}


def _targets(expr: object) -> set[str]:
    """Resolve the underlying written signal, including slice/member writes."""
    if not isinstance(expr, Mapping):
        return set()
    kind = expr.get("kind")
    if kind == "NamedValue":
        return {_symbol(expr)} - {""}
    if kind in {"MemberAccess", "ElementSelect", "RangeSelect", "Conversion"}:
        return _targets(expr.get("value") or expr.get("operand"))
    if kind in {"Concatenation", "StreamingConcatenation"}:
        result: set[str] = set()
        for part in expr.get("operands", ()):
            result.update(_targets(part))
        return result
    if kind == "Assignment":
        return _targets(expr.get("left"))
    return set()


def _assignments(node: object, guards: frozenset[str] = frozenset()):
    """Yield each procedural assignment with its enclosing control operands.

    Only statement/expression structures are inspected. A separate dependency
    is constructed for every assignment; unrelated assignments in one always
    block must never create a false path between their variables.
    """
    if isinstance(node, list):
        for item in node:
            yield from _assignments(item, guards)
        return
    if not isinstance(node, Mapping):
        return
    kind = node.get("kind")
    if kind == "Assignment":
        yield _targets(node.get("left")), _signals(node.get("right")) | set(guards)
        return
    if kind == "Conditional":
        conditions = node.get("conditions", ())
        control = set(guards)
        for condition in conditions:
            control.update(_signals(condition.get("expr")) if isinstance(condition, Mapping) else ())
        if not conditions:
            control.update(_signals(node.get("condition")))
        branch_guards = frozenset(control)
        yield from _assignments(node.get("ifTrue"), branch_guards)
        yield from _assignments(node.get("ifFalse"), branch_guards)
        return
    if kind in {"Case", "CaseStatement"}:
        control = frozenset(set(guards) | _signals(node.get("expr")))
        for item in node.get("items", ()):
            yield from _assignments(item, control)
        return
    if kind == "ForLoop":
        control = frozenset(set(guards) | _signals(node.get("stopExpr")))
        yield from _assignments(node.get("body"), control)
        return
    # Expression statements, sequential blocks, generate wrappers, etc.
    for key, value in node.items():
        if key not in {"sourceRange", "type", "addr", "timing", "source_file", "definition"}:
            yield from _assignments(value, guards)


def _reachable(start: str, links: Mapping[str, set[str]],
               endpoints: Mapping[str, list[tuple[str, str]]],
               other_boundaries: set[str]) -> tuple[set[str], bool, int, set[str]]:
    """Return register clocks, resolved FF paths and data-boundary encounters.

    Phase 1 visits all structural paths without crossing a sequential edge.
    Phase 2 retains every unresolved FF separately from boundary feedthroughs.
    Callers may only close an input-to-output feedthrough against independently
    proven input first-FF domains; a coincidentally matching output FF alone
    never licenses a partial or asynchronous input path.
    """
    pending = deque([start])
    visited: set[str] = set()
    clocks: set[str] = set()
    complete = True
    count = 0
    boundary_inputs: set[str] = set()
    while pending:
        symbol = pending.popleft()
        if symbol in visited:
            continue
        visited.add(symbol)
        if symbol in endpoints:
            for clock, state in endpoints[symbol]:
                count += 1
                if state != "resolved":
                    complete = False
                if clock:
                    clocks.add(clock)
            # An FF ends this *path*, but the same net can feed additional
            # combinational branches and other FFs. Those branches remain
            # reachable; there are no D->Q edges in the combinational graph.
        if symbol in other_boundaries and symbol != start:
            # An output can have both FF launch paths and independent direct
            # input-to-output paths; preserve these instead of discarding them.
            boundary_inputs.add(symbol)
        pending.extend(links.get(symbol, ()))
    return clocks, complete and count > 0, count, boundary_inputs


def inspect_io_cones(root: Mapping[str, Any], ports: Mapping[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    """Build a global hierarchical signal graph and collect first FF domains.

    Phase 1 builds directed combinational nets and transparent clock aliases.
    Phase 2 resolves every process clock back to an actual top clock input.
    Phase 3 traces inputs forward to the *first reader FF* and outputs backward
    to the *first writer FF*. Results remain undecided for incomplete cones.
    """
    flow: dict[str, set[str]] = defaultdict(set)
    reverse: dict[str, set[str]] = defaultdict(set)
    wire: dict[str, set[str]] = defaultdict(set)
    # Each output driver has an edge polarity: 0 is a wire, 1 is bitwise
    # inversion and None is an opaque combinational transform.
    clock_drivers: dict[str, set[tuple[str, int | None]]] = defaultdict(set)
    seq: list[tuple[set[str], set[str], tuple[str, ...], str]] = []
    top_symbols: dict[str, str] = {}
    for member in _scope_members(root.get("body", {})):
        if member.get("kind") == "Port":
            ident = _symbol(member)
            if ident:
                top_symbols[member["name"]] = ident

    def connect(src: str, dst: str, *, direct: bool = False, invert: bool = False) -> None:
        if not src or not dst or src == dst:
            return
        flow[src].add(dst)
        reverse[dst].add(src)
        clock_drivers[dst].add((src, 1 if invert else 0 if direct else None))
        if direct:
            wire[src].add(dst)

    def visit(instance: Mapping[str, Any], path: str) -> None:
        body = instance.get("body")
        if not isinstance(body, Mapping):
            return
        for member in _scope_members(body):
            kind = member.get("kind")
            if kind == "Instance":
                child_body = member.get("body")
                if not isinstance(child_body, Mapping):
                    continue
                child_ports = {p["name"]: p for p in _scope_members(child_body)
                               if p.get("kind") == "Port" and p.get("name")}
                for con in member.get("connections", ()):
                    if not isinstance(con, Mapping):
                        continue
                    port = con.get("port")
                    if not isinstance(port, Mapping):
                        continue
                    child = child_ports.get(port.get("name"))
                    if not child:
                        continue
                    ident, expr = _symbol(child), con.get("expr")
                    if child.get("direction") == "In":
                        for src in _signals(expr):
                            connect(src, ident, direct=(_direct_signal(expr) == src))
                    elif child.get("direction") == "Out":
                        targets = _targets(expr)
                        # An aggregate output bound to a concatenation drives
                        # each underlying lvalue. Tracking the entire vector
                        # conservatively may merge independent bit domains;
                        # those become ambiguous, never silently selected.
                        for dst in targets:
                            connect(ident, dst, direct=(len(targets) == 1 and
                                                        _direct_signal(expr) == dst))
                    # InOut and non-lvalue output expressions are unresolved:
                    # they must not create guessed connectivity.
                visit(member, path + "." + str(member.get("name", "?")))
            elif kind == "ContinuousAssign":
                expr = member.get("assignment")
                if not isinstance(expr, Mapping) or expr.get("kind") != "Assignment":
                    continue
                targets = _targets(expr.get("left"))
                srcs = _signals(expr.get("right"))
                if not srcs:
                    # A constant or unsupported expression is still a driver.
                    # Do not report a forwarded clock beside that driver.
                    for dst in targets:
                        clock_drivers[dst].add(("", None))
                rhs = expr.get("right")
                inv_source = (_direct_signal(rhs.get("operand"))
                              if isinstance(rhs, Mapping) and rhs.get("kind") == "UnaryOp"
                              and rhs.get("op") == "BitwiseNot" and rhs.get("type") in {"logic", "bit"}
                              else "")
                for src in srcs:
                    for dst in targets:
                        connect(src, dst, direct=(len(targets) == 1 and
                                                 _direct_signal(rhs) == src and
                                                 _direct_signal(expr.get("left")) == dst),
                                invert=(len(targets) == 1 and inv_source == src and
                                        _direct_signal(expr.get("left")) == dst))
            elif kind == "ProceduralBlock":
                statement = member.get("body", {})
                edges = _edge_events(statement)
                if edges:
                    guards = _conditional_guards(statement)
                    different = {sym for sym, _ in edges}
                    resets = different & guards if len(different) > 1 else set()
                    if len(different) > 1 and len(resets) == 1:
                        clock_ids = tuple(sym for sym, _ in edges if sym not in resets)
                    elif len(edges) == 1 and edges[0][1] == "posedge":
                        clock_ids = (edges[0][0],)
                    else:
                        clock_ids = ()
                    reads, writes = _process_reads(statement.get("stmt", {}))
                    seq.append((reads, writes, clock_ids, path))
                elif member.get("procedureKind") not in {"Initial", "Final", "AlwaysLatch"}:
                    for dsts, srcs in _assignments(statement):
                        for dst in dsts:
                            # Procedural combinational logic is not a proven
                            # transparent/inverting clock connection.
                            clock_drivers[dst].add(("", None))
                        for src in srcs:
                            for dst in dsts:
                                connect(src, dst)

    visit(root, str(root.get("name", "top")))
    # Only direct wire aliases carry *clock identity*. Combinational data
    # dependencies may pass a gate/mux; derived clock semantics may not.
    clock_aliases: dict[str, set[str]] = defaultdict(set)
    for name, ident in top_symbols.items():
        if ports[name]["direction"] != "input":
            continue
        pending = deque([ident])
        seen: set[str] = set()
        while pending:
            sym = pending.popleft()
            if sym in seen:
                continue
            seen.add(sym)
            clock_aliases[sym].add(name)
            pending.extend(wire.get(sym, ()))

    reads_at: dict[str, list[tuple[str, str]]] = defaultdict(list)
    writes_at: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for reads, writes, clock_ids, _ in seq:
        resolved: set[str] = set()
        for ident in clock_ids:
            resolved.update(name for name in clock_aliases.get(ident, ())
                            if ports[name]["direction"] == "input")
        if len(resolved) == 1 and len(clock_ids) == 1:
            clock, state = next(iter(resolved)), "resolved"
        else:
            clock, state = "", "unresolved"
        for ident in reads:
            reads_at[ident].append((clock, state))
        for ident in writes:
            writes_at[ident].append((clock, state))

    def output_clock(start: str) -> tuple[str, bool] | None:
        """Prove a complete single-source clock path, accounting for inversion.

        Any combinational operation other than a scalar inversion, unknown
        symbol, register driver, cycle, or second source rejects the proof.
        This is deliberately independent of names and project settings.
        """
        input_ids = {ident: name for name, ident in top_symbols.items()
                     if ports[name]["direction"] == "input"}
        sequential_writes = {ident for _, writes, _, _ in seq for ident in writes}
        pending = deque([(start, 0, frozenset())])
        sources: set[tuple[str, int]] = set()
        complete = True
        while pending:
            sym, parity, parents = pending.popleft()
            if sym in parents or sym in sequential_writes:
                complete = False
                continue
            if sym in input_ids:
                sources.add((input_ids[sym], parity))
                continue
            drivers = clock_drivers.get(sym, ())
            if not drivers:
                complete = False
                continue
            for src, inversion in drivers:
                if inversion is None:
                    complete = False
                else:
                    pending.append((src, parity ^ inversion, parents | {sym}))
        if not complete or len(sources) != 1:
            return None
        source, inversion = next(iter(sources))
        if ports[source].get("role") != "clock-candidate":
            return None
        return source, bool(inversion)

    result: dict[str, dict[str, object]] = {}
    input_ids = {ident: name for name, ident in top_symbols.items()
                 if ports[name]["direction"] == "input"}
    # An elaborated input can be present in the top but have no active data
    # consumer in this variant. A child port connection by itself is NOT a
    # consumer: look through the hierarchy for a sequential reader or an
    # observable output. This is a graph observation, not a statement that
    # the source RTL never uses the pin (e.g. another parameterization may).
    data_sinks = set(reads_at) | {
        ident for name, ident in top_symbols.items()
        if ports[name]["direction"] == "output"
    }
    # Reverse traversal is shared for all inputs: one graph pass rather than
    # a separate path search for every boundary pin.
    pending = deque(data_sinks)
    while pending:
        for upstream in reverse.get(pending.popleft(), ()):
            if upstream not in data_sinks:
                data_sinks.add(upstream)
                pending.append(upstream)

    # Resolve input acquisition before output provenance. A direct input to
    # output path may share the same domain as its FF launch paths, but only
    # if the input's *own* first-register cone is complete and unique.
    for ident, name in input_ids.items():
        clocks, complete, count, _ = _reachable(ident, flow, reads_at, set())
        result[name] = {"io_clock_sources": sorted(clocks),
                        "io_data_sink": "observed" if ident in data_sinks else "none-observed",
                        "io_clock_complete": complete,
                        "io_frontier": "first-register-input" if count else "no-register-frontier",
                        "io_register_events": count,
                        "io_feedthrough_inputs": [],
                        "io_reference_kind": "first-ff" if complete else "unresolved",
                        "io_clock_output_source": "",
                        "io_clock_output_inverted": False}

    for name, ident in top_symbols.items():
        if ports[name]["direction"] == "input":
            continue
        if ports[name]["direction"] == "output":
            clocks, complete, count, boundary_hits = _reachable(
                ident, reverse, writes_at, set(input_ids))
            feedthrough = sorted(input_ids[sym] for sym in boundary_hits)
            if feedthrough:
                # Never accept a mixed cone just because its FF part has one
                # clock. Every bypassed input must independently reach only
                # that same clock at a completely resolved first FF.
                complete = (complete and len(clocks) == 1 and all(
                    result[pin]["io_clock_complete"] and
                    set(result[pin]["io_clock_sources"]) == clocks
                    for pin in feedthrough))
            frontier = "last-register-output" if count else "no-register-frontier"
        else:
            clocks, complete, count, feedthrough, frontier = (
                set(), False, 0, [], "inout-unresolved")
        output_origin = output_clock(ident) if ports[name]["direction"] == "output" else None
        result[name] = {"io_clock_sources": sorted(clocks),
                        "io_clock_complete": complete,
                        "io_frontier": frontier,
                        "io_register_events": count,
                        "io_feedthrough_inputs": feedthrough,
                        "io_reference_kind": ("mixed-ff-feedthrough" if complete and feedthrough
                                              else "last-ff" if complete else "unresolved"),
                        "io_clock_output_source": output_origin[0] if output_origin else "",
                        "io_clock_output_inverted": output_origin[1] if output_origin else False}
    return result
