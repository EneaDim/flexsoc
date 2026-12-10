"""Inspect Slang's *elaborated* AST without interpreting SystemVerilog text.

The output is deliberately conservative: symbol identities and direct assignments
can establish a boundary connection; a port name or an unanalysed expression
cannot. Raw ``ast.json`` remains the primary evidence for CDC and RDC.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping


def _nodes(value: object):
    """Visit JSON nodes while avoiding recursive walks through source strings."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _nodes(child)


def _symbol(node: object) -> str:
    """Resolve Slang's symbol identity, which is usually ``'<addr> <name>'``.

    Port ``addr`` is *not* its ``internalSymbol``. Clock processes reference
    the latter, so a port's own address must never replace it.
    """
    if isinstance(node, str):
        return node.split(" ", 1)[0]
    if not isinstance(node, Mapping):
        return ""
    ref = node.get("symbol") or node.get("internalSymbol")
    if ref is None:
        return ""
    return str(ref).split(" ", 1)[0]


def _direct_signal(node: object) -> str:
    """Accept only a single symbol, optionally wrapped in a transparent cast.

    Concatenations, muxes, bit-selects and logic operations need a real fan-in
    analysis. Treating one operand as the signal's identity would be unsafe.
    """
    if not isinstance(node, Mapping):
        return ""
    kind = node.get("kind")
    if kind == "NamedValue":
        return _symbol(node)
    if kind == "Conversion":
        operand = node.get("operand")
        if not isinstance(operand, Mapping):
            return ""
        # A width/type-changing cast is not necessarily a transparent wire.
        if node.get("type") and operand.get("type") and node["type"] != operand["type"]:
            return ""
        return _direct_signal(operand)
    if kind == "Assignment":
        return _direct_signal(node.get("left"))
    return ""


def _scope_members(body: Mapping[str, Any]):
    """Flatten generated scopes but stop at child instance boundaries."""
    for member in body.get("members", ()):
        if not isinstance(member, dict):
            continue
        if member.get("kind") in {"GenerateBlock", "GenerateBlockArray", "StatementBlock"}:
            yield from _scope_members(member)
        else:
            yield member


def _forward_aliases(members: list[dict[str, Any]], origin: dict[str, str]) -> dict[str, str]:
    """Follow direct continuous assignments until their sources stabilize.

    ``assign local = input_port`` is a provable alias through the elaborated
    syntax; ``assign local = a & b`` is not. A symbol reached from conflicting
    boundary sources becomes unresolved instead of choosing one arbitrarily.
    """
    edges: list[tuple[str, str]] = []
    for member in members:
        if member.get("kind") != "ContinuousAssign":
            continue
        expr = member.get("assignment")
        if not isinstance(expr, dict) or expr.get("kind") != "Assignment":
            continue
        dst = _direct_signal(expr.get("left"))
        src = _direct_signal(expr.get("right"))
        if dst and src:
            edges.append((dst, src))
    # Local nets can be declared after their continuous assignments. Resolve
    # all direct aliases in bounded passes; no regex or source-order guesses.
    sources: dict[str, set[str]] = {ident: {name} for ident, name in origin.items()}
    for _ in range(len(edges) + 1):
        changed = False
        for dst, src in edges:
            incoming = sources.get(src, set())
            if incoming and not incoming <= sources.get(dst, set()):
                sources.setdefault(dst, set()).update(incoming)
                changed = True
        if not changed:
            break
    return {ident: next(iter(names)) for ident, names in sources.items()
            if len(names) == 1}



def _edge_events(node: object) -> list[tuple[str, str]]:
    """Find Slang SignalEvent nodes with a direct edge-triggered symbol."""
    events = []
    for item in _nodes(node):
        if item.get("kind") not in {"SignalEvent", "SignalEventControl"}:
            continue
        edge = str(item.get("edge", "")).lower()
        if "pos" not in edge and "neg" not in edge:
            continue
        ident = _direct_signal(item.get("expr"))
        if ident:
            events.append((ident, "negedge" if "neg" in edge else "posedge"))
    return list(dict.fromkeys(events))


def _conditional_guards(node: object) -> set[str]:
    """Identify a *simple* first-branch reset guard in a timed process.

    Slang serializes the procedural body under ``Timed.stmt``. Its first
    condition may test a reset directly (``if (rst)``) or with logical
    negation (``if (!rst_n)``). Inspect only that first condition: nested
    enables, later ``else if`` branches and compound expressions do not
    establish asynchronous reset intent.

    The guard is *evidence*, not a general-purpose SV reset detector. If it
    is not a single symbol, the multi-edge process stays ambiguous.
    """
    if not isinstance(node, Mapping):
        return set()
    stmt = node.get("stmt")
    while isinstance(stmt, Mapping) and stmt.get("kind") in {"Block", "StatementList"}:
        stmt = stmt.get("body")
        if isinstance(stmt, list):
            stmt = stmt[0] if stmt else None
    if not isinstance(stmt, Mapping) or stmt.get("kind") not in {
        "Conditional", "ConditionalStatement", "IfStatement"
    }:
        return set()
    condition = stmt.get("condition") or stmt.get("predicate")
    if condition is None and isinstance(stmt.get("conditions"), list):
        first = stmt["conditions"][0] if stmt["conditions"] else None
        condition = first.get("expr") if isinstance(first, Mapping) else None
    if not isinstance(condition, Mapping):
        return set()
    if condition.get("kind") == "UnaryOp" and (
        condition.get("op") == "LogicalNot" or
        (condition.get("op") == "BitwiseNot" and condition.get("type") in {"logic", "bit"})
    ):
        # A one-bit bitwise complement is a valid active-low reset guard.
        # A vector complement cannot establish a scalar reset identity.
        condition = condition.get("operand")
    ident = _direct_signal(condition)
    return {ident} if ident else set()


def _process_reads(node: object) -> tuple[set[str], set[str]]:
    """Collect data reads/writes, excluding sensitivity controls and metadata."""
    reads: set[str] = set()
    writes: set[str] = set()

    def walk(item: object, target: bool = False):
        if isinstance(item, list):
            for child in item:
                walk(child, target)
            return
        if not isinstance(item, dict):
            return
        kind = item.get("kind")
        if kind in {"SignalEvent", "EventList", "SignalEventControl", "EventListControl",
                    "ImplicitEventControl", "TimingControl"}:
            return
        if kind == "NamedValue":
            ident = _symbol(item)
            if ident:
                (writes if target else reads).add(ident)
            return
        if kind == "Assignment":
            walk(item.get("left"), True)
            walk(item.get("right"))
            return
        for key, value in item.items():
            if key not in {"sourceRange", "type", "addr"}:
                walk(value, target)

    walk(node)
    return reads, writes


def inspect_ast(ast: Mapping[str, Any], top: str) -> dict[str, object]:
    """Build a boundary index from elaborated identity and source connections.

    1. Resolve real top input/output ports by ``internalSymbol``.
    2. Walk child instance port connections and direct continuous aliases.
    3. Associate edge events with *reachable* boundary sources.
    4. Mark unprovable single-edge/reset roles as ambiguous; never derive
       frequency, reset polarity, generated-clock ratios or I/O timing here.
    """
    design = ast.get("design")
    members = design.get("members", []) if isinstance(design, dict) else []
    roots = [node for node in members if isinstance(node, dict) and
             node.get("kind") == "Instance" and node.get("name") == top]
    if len(roots) != 1 or not isinstance(roots[0].get("body"), dict):
        raise ValueError(f"Slang AST must contain exactly one elaborated top instance: {top}")
    root = roots[0]
    ports: dict[str, dict[str, object]] = {}
    direct: dict[str, str] = {}
    for member in _scope_members(root["body"]):
        if member.get("kind") != "Port":
            continue
        name = member.get("name")
        direction = {"In": "input", "Out": "output", "InOut": "inout"}.get(member.get("direction"))
        if not isinstance(name, str) or not name or direction is None or name in ports:
            raise ValueError(f"unsupported/duplicated elaborated top port: {name!r}")
        ports[name] = {"name": name, "direction": direction, "role": "data",
                       "clock_sources": [], "reset_sources": [], "evidence": "slang-port"}
        ident = _symbol(member)
        if ident:
            direct[ident] = name
    if not ports:
        raise ValueError(f"Slang AST has no elaborated ports for {top}")

    clocks: set[str] = set()
    resets: set[str] = set()
    ambiguous: set[str] = set()
    clock_usage: dict[str, set[str]] = defaultdict(set)
    reset_usage: dict[str, set[str]] = defaultdict(set)
    events: list[dict[str, str]] = []
    unresolved_events: list[dict[str, str]] = []
    traversed: list[str] = []

    def visit(instance: Mapping[str, Any], bindings: dict[str, str], path: str) -> None:
        """Visit an instance using that scope's symbol-to-top-port mapping."""
        body = instance.get("body")
        if not isinstance(body, dict):
            return
        traversed.append(path)
        local = list(_scope_members(body))
        origin = _forward_aliases(local, bindings)
        for member in local:
            kind = member.get("kind")
            if kind == "Instance":
                child_bindings: dict[str, str] = {}
                child_ports = {p.get("name"): _symbol(p) for p in _scope_members(member.get("body", {}))
                               if p.get("kind") == "Port"} if isinstance(member.get("body"), dict) else {}
                for con in member.get("connections", ()):
                    if not isinstance(con, dict):
                        continue
                    ref = con.get("port")
                    ident = ""
                    if isinstance(ref, dict):
                        ident = child_ports.get(ref.get("name"), "") or _symbol(ref)
                    else:
                        ident = _symbol(ref)
                    driver = _direct_signal(con.get("expr"))
                    if ident and driver and driver in origin:
                        child_bindings[ident] = origin[driver]
                visit(member, child_bindings, path + "." + str(member.get("name", "?")))
            elif kind == "ProceduralBlock":
                controls = member.get("body", {})
                edge_symbols = _edge_events(controls)
                resolved = [(ident, origin[ident], edge) for ident, edge in edge_symbols
                            if ident in origin and ports[origin[ident]]["direction"] == "input"]
                # A clock can be generated inside a child and not have a direct
                # top-input identity. It still exists in Slang's event list.
                # Dropping it *before* reset classification turns the other
                # event (often an asynchronous reset) into a fake clock.
                guards = _conditional_guards(controls)
                distinct_edges = {ident for ident, _ in edge_symbols}
                reset_edges = distinct_edges & guards if len(distinct_edges) > 1 else set()
                # A multi-edge process needs exactly one proven reset guard.
                # Two possible reset guards or two edges of the same signal
                # never justify guessing a clock/reset split.
                unknown_group = len(edge_symbols) > 1 and (
                    len(distinct_edges) <= 1 or len(reset_edges) != 1)
                resolved_ids = {ident for ident, _, _ in resolved}
                for ident, edge in edge_symbols:
                    if ident not in resolved_ids:
                        # Preserve the Slang signal label, not an unstable
                        # in-process address: future CDC/RDC can inspect the
                        # complete native AST for the corresponding path.
                        label = next((str(item.get("expr", {}).get("symbol", ""))
                                      for item in _nodes(controls)
                                      if item.get("kind") in {"SignalEvent", "SignalEventControl"}
                                      and _direct_signal(item.get("expr")) == ident), "")
                        unresolved_events.append({"instance": path,
                                                  "signal": label.split(" ", 1)[-1] if label else "<expression>",
                                                  "edge": edge})
                for ident, name, edge in resolved:
                    if unknown_group or (len(edge_symbols) == 1 and edge == "negedge" and ident not in guards):
                        ambiguous.add(name)
                        role = "edge-ambiguous"
                    elif ident in reset_edges:
                        resets.add(name)
                        role = "reset-candidate"
                    else:
                        clocks.add(name)
                        role = "clock-candidate"
                    events.append({"instance": path, "port": name, "edge": edge, "role": role})
                reads, writes = _process_reads(controls)
                active = [name for ident, name, edge in resolved
                          if ident not in reset_edges and name not in ambiguous]
                for ident in reads | writes:
                    if ident in origin:
                        clock_usage[origin[ident]].update(active)
                for ident, name, _ in resolved:
                    if ident in reset_edges:
                        reset_usage[name].update(active)

    visit(root, direct, top)
    for name, info in ports.items():
        if info["direction"] == "input" and name in clocks & resets:
            info["role"] = "edge-ambiguous"
            info["evidence"] = "slang-conflicting-edge-roles"
        elif info["direction"] == "input" and name in clocks:
            info["role"] = "clock-candidate"
            info["evidence"] = "slang-event"
        elif info["direction"] == "input" and name in resets:
            info["role"] = "reset-candidate"
            info["evidence"] = "slang-event-and-guard"
        elif info["direction"] == "input" and name in ambiguous:
            info["role"] = "edge-ambiguous"
            info["evidence"] = "slang-edge-role-not-proven"
        info["clock_sources"] = sorted(clock_usage[name])
        info["reset_sources"] = sorted(reset_usage[name])
    from .io_cones import inspect_io_cones
    for name, cone in inspect_io_cones(root, ports).items():
        ports[name].update(cone)
        if cone.get("io_clock_output_source"):
            ports[name]["role"] = ("inverted-clock" if cone["io_clock_output_inverted"]
                                    else "forwarded-clock")
            ports[name]["evidence"] = "slang-transparent-clock-path"
            ports[name]["clock_sources"] = [cone["io_clock_output_source"]]
        elif ports[name]["role"] == "data":
            ports[name]["clock_sources"] = cone["io_clock_sources"]
    return {"ports": list(ports.values()), "events": events,
            "unresolved_events": unresolved_events, "instances": traversed,
            "coverage": "elaborated direct symbol connections and continuous aliases",
            "limitations": ["clock/reset intent is not encoded by Slang itself",
                            "complex expressions and generated clocks require fan-in analysis",
                            "periods, reset polarities and I/O contracts must be configured"]}
