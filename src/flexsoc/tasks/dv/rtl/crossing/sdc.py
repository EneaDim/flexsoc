"""Resolve a deliberately bounded, declarative SDC subset over elaborated RTL.

This module records timing intent, not clock-domain safety. It never evaluates
Tcl, changes RTL, or interprets a timing exception as a CDC waiver.
"""

from collections import Counter, defaultdict
from collections.abc import Iterator, Set
from dataclasses import asdict, dataclass
from itertools import combinations, product
import math
import re

from flexsoc.tasks.design.rtl.graph.analysis import _symbol
from .design import Design, _scalar


@dataclass(frozen=True)
class ObjectRef:
    """An exact elaborated object; port/pin symbols identify the internal signal."""

    kind: str
    name: str
    symbol: str
    direction: str = ""


@dataclass(frozen=True)
class Clock:
    """A declared primary, virtual, or generated clock, without inferred safety."""

    name: str
    line: int
    target: ObjectRef | None
    period: float | None = None
    waveform: tuple[float, float] | None = None
    source: ObjectRef | None = None
    master: str | None = None
    divide_by: int = 1
    multiply_by: int = 1
    invert: bool = False


@dataclass(frozen=True)
class ClockGroup:
    """A declared timing relationship between disjoint clock groups."""

    line: int
    groups: tuple[tuple[str, ...], ...]
    kind: str = "asynchronous"
    name: str | None = None


@dataclass(frozen=True)
class IoDelay:
    """A declared external timing reference, not a proven external launch domain."""

    line: int
    direction: str
    clock: str
    bound: str
    delay: float
    ports: tuple[ObjectRef, ...]


@dataclass(frozen=True)
class StaDirective:
    """A recognized and bound STA-only directive with no crossing semantics."""

    line: int
    command: str
    value: float
    targets: tuple[ObjectRef, ...]


@dataclass(frozen=True)
class CaseAssignment:
    """An explicit stable-mode value, not evidence of safe mode transitions."""

    line: int
    value: int
    targets: tuple[ObjectRef, ...]


@dataclass(frozen=True)
class TimingException:
    """A clock-to-clock timing directive; never a structural protection claim."""

    line: int
    command: str
    from_clocks: tuple[str, ...]
    to_clocks: tuple[str, ...]
    value: int | float | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Constraints:
    """Resolved declarations in file order; values retain the SDC timing units."""

    clocks: tuple[Clock, ...]
    groups: tuple[ClockGroup, ...]
    delays: tuple[IoDelay, ...]
    sta_only: tuple[StaDirective, ...]
    cases: tuple[CaseAssignment, ...] = ()
    exceptions: tuple[TimingException, ...] = ()


@dataclass(frozen=True)
class _Word:
    """A single literal Tcl word or an explicitly permitted object selector."""

    text: str
    kind: str = "bare"


# Braces inside a selector can protect literal generated-instance indices.
# Nothing else is evaluated, expanded, or interpreted as Tcl.
_BRACED = r"\{[^{}\n]*\}"
_QUOTED = r'"[^"\n]*"'
_SELECTOR = rf"\[(?:{_BRACED}|{_QUOTED}|[^\[\]{{}}\"\n])*\]"
_TOKEN = re.compile(rf"{_SELECTOR}|{_BRACED}|{_QUOTED}|[^\s\[\]{{}}\";#$\\]+")
_SEGMENT = r"[A-Za-z_][A-Za-z0-9_.-]*(?:\[-?\d+\])*"
_NAME = re.compile(rf"{_SEGMENT}(?:/{_SEGMENT})*")
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _commands(text: str) -> Iterator[tuple[int, str]]:
    """Yield source line numbers and one command per logical line."""
    text = text.replace("\r\n", "\n")
    if any(ord(char) < 32 and char not in "\n\t" for char in text):
        raise ValueError("SDC contains an unsupported control character")
    if text.endswith("\\"):
        raise ValueError("SDC ends with an unfinished continuation")
    pending = ""
    start = 1
    for line, physical in enumerate(text.split("\n"), 1):
        if not pending:
            start = line
        if physical.endswith("\\"):
            pending += physical[:-1] + " "
            continue
        command = (pending + physical).strip()
        pending = ""
        if command and not command.startswith("#"):
            yield start, command
    if pending:
        raise ValueError(f"SDC line {start}: unfinished continuation")


def _words(text: str) -> list[_Word]:
    """Tokenize whitespace-delimited words without substitutions or concatenation."""
    result = []
    position = 0
    while position < len(text):
        if text[position].isspace():
            position += 1
            continue
        match = _TOKEN.match(text, position)
        if not match or (match.end() < len(text) and not text[match.end()].isspace()):
            raise ValueError(f"unsupported Tcl syntax near {text[position:]!r}")
        raw = match.group()
        if raw.startswith("["):
            word = _Word(raw[1:-1], "selector")
        elif raw.startswith(("{", '"')):
            word = _Word(raw[1:-1], "literal")
            if any(char in word.text for char in "$\\;#") or (
                    raw.startswith('"') and any(char in word.text for char in "[]")):
                raise ValueError(f"unsupported Tcl literal {raw!r}")
        else:
            word = _Word(raw)
        result.append(word)
        position = match.end()
    return result


def _names(word: _Word) -> tuple[str, ...]:
    """Accept only exact names, not patterns, filters, or nested Tcl lists."""
    names = tuple(word.text.split()) if word.kind != "selector" else ()
    if not names or any(not _NAME.fullmatch(name) for name in names):
        raise ValueError(f"expected exact literal object name(s), got {word.text!r}")
    if len(set(names)) != len(names):
        raise ValueError(f"duplicate object name in {word.text!r}")
    return names


def _name(word: _Word) -> str:
    """Require one exact literal name."""
    names = _names(word)
    if len(names) != 1:
        raise ValueError("expected one name")
    return names[0]


def _number(word: _Word) -> float:
    """Read a finite numeric literal without evaluating expressions."""
    if word.kind == "selector" or not _NUMBER.fullmatch(word.text):
        raise ValueError(f"expected a finite number, got {word.text!r}")
    value = float(word.text)
    if not math.isfinite(value):
        raise ValueError(f"expected a finite number, got {word.text!r}")
    return value


def _positive_integer(word: _Word) -> int:
    """Read an explicitly positive generated-clock factor."""
    if word.kind == "selector" or not re.fullmatch(r"[0-9]+", word.text):
        raise ValueError("generated-clock factor must be a positive integer")
    value = int(word.text)
    if value < 1:
        raise ValueError("generated-clock factor must be a positive integer")
    return value


def _arguments(words: list[_Word], values: Set[str], flags: Set[str] = frozenset(),
               repeated: Set[str] = frozenset()) -> tuple[dict[str, list[_Word]], list[_Word]]:
    """Separate command-specific options from positional words; reject unknown options."""
    options: dict[str, list[_Word]] = {}
    positional = []
    i = 0
    while i < len(words):
        word = words[i]
        key = word.text
        if word.kind != "bare" or not key.startswith("-") or _NUMBER.fullmatch(key):
            positional.append(word)
            i += 1
            continue
        if key not in values and key not in flags:
            raise ValueError(f"unsupported option {key}")
        if key in options and key not in repeated:
            raise ValueError(f"duplicate option {key}")
        options.setdefault(key, [])
        if key in values:
            i += 1
            if i >= len(words):
                raise ValueError(f"missing value for {key}")
            options[key].append(words[i])
        i += 1
    return options, positional


def _required(options: dict[str, list[_Word]], key: str) -> _Word:
    """Read a required singleton option."""
    if key not in options:
        raise ValueError(f"missing required option {key}")
    return options[key][0]


def collect_objects(ast: dict, top: str) -> dict[str, dict[str, list[ObjectRef]]]:
    """Index observed top ports, child ports and instances without guessing net names.

    Only actual Port and Instance nodes are indexed. Unresolved/opaque objects
    are not silently replaced by internal variable names or port addresses.
    """
    roots = [node for node in ast["design"]["members"]
             if node.get("kind") == "Instance" and node.get("name") == top]
    if len(roots) != 1 or not isinstance(roots[0].get("body"), dict):
        raise ValueError(f"missing unique elaborated top: {top}")
    objects: dict[str, dict[str, list[ObjectRef]]] = {
        "get_ports": {}, "get_pins": {}, "get_cells": {},
    }

    def add(selector: str, ref: ObjectRef) -> None:
        """Retain multiple matches so ambiguous names cannot bind silently."""
        objects[selector].setdefault(ref.name, []).append(ref)

    def visit(body: dict, path: str, array: bool = False) -> None:
        """Index actual hierarchy segments, never splitting an escaped name on dots."""
        for member in body.get("members", ()):
            if not isinstance(member, dict) or member.get("isUninstantiated"):
                continue
            kind = member.get("kind")
            name = member.get("name", "")
            if kind == "GenerateBlock" and array and not name:
                index = member.get("constructIndex")
                if type(index) is int:
                    visit(member, f"{path}[{index}]")
                continue
            if not isinstance(name, str) or not re.fullmatch(
                    r"[A-Za-z_][A-Za-z0-9_]*(?:\[-?\d+\])*", name):
                continue
            qualified = f"{path}/{name}" if path else name
            if kind == "Port" and _symbol(member):
                if member.get("direction") not in {"In", "Out", "InOut"}:
                    continue
                if not path:
                    add("get_ports", ObjectRef("port", name, _symbol(member), member["direction"]))
                else:
                    add("get_pins", ObjectRef("pin", qualified, _symbol(member), member["direction"]))
            elif kind == "Instance":
                addr = member.get("addr")
                if addr is not None:
                    add("get_cells", ObjectRef("cell", qualified, str(addr)))
                if isinstance(member.get("body"), dict):
                    visit(member["body"], qualified)
            elif kind in {"GenerateBlock", "GenerateBlockArray"}:
                visit(member, qualified, kind == "GenerateBlockArray")

    visit(roots[0]["body"], "")
    return objects


def _select(word: _Word, objects: dict[str, dict[str, list[ObjectRef]]],
                     clocks: dict[str, Clock], allowed: set[str],
                     default: str | None = None) -> tuple[ObjectRef, ...]:
    """Bind exact names in one permitted object namespace, rejecting zero/multiple matches."""
    if word.kind == "selector":
        parts = _words(word.text)
        if len(parts) != 2 or parts[0].kind != "bare":
            raise ValueError(f"unsupported selector {word.text!r}")
        selector, names_word = parts[0].text, parts[1]
    else:
        selector, names_word = default, word
    if selector not in allowed:
        raise ValueError(f"unexpected or unsupported selector {selector!r}")
    return resolve_objects(selector, _names(names_word), objects, clocks)


def resolve_objects(selector: str, names: tuple[str, ...],
                    objects: dict[str, dict[str, list[ObjectRef]]],
                    clocks: dict[str, Clock]) -> tuple[ObjectRef, ...]:
    """Resolve literal names in the specified namespace, without guessing aliases."""
    if selector == "get_clocks":
        inventory = {name: [ObjectRef("clock", name, name)] for name in names if name in clocks}
    elif selector in objects:
        inventory = objects[selector]
    else:
        raise ValueError(f"unsupported selector {selector!r}")
    if not names or len(set(names)) != len(names) or any(not _NAME.fullmatch(n) for n in names):
        raise ValueError("expected distinct exact literal object names")
    resolved = []
    for name in names:
        matches = inventory.get(name, ())
        if len(matches) != 1:
            reason = "unresolved" if not matches else "ambiguous"
            raise ValueError(f"{reason} {selector} object {name!r}")
        resolved.append(matches[0])
    return tuple(resolved)


def _one_object(word: _Word, objects: dict, clocks: dict, allowed: set[str]) -> ObjectRef:
    """Require one physical target/source or clock reference."""
    refs = _select(word, objects, clocks, allowed)
    if len(refs) != 1:
        raise ValueError("expected exactly one object")
    return refs[0]


def resolve_sdc(text: str, ast: dict, top: str) -> Constraints:
    """Parse and resolve supported commands, failing explicitly on incomplete input.

    Clock references must follow their declarations. No Tcl or native tool is
    executed. This is intentionally not an STA evaluator; later consumers must
    resolve physical clock roots and compare the declarations with project intent.
    """
    objects = collect_objects(ast, top)
    clocks: dict[str, Clock] = {}
    targets: dict[str, str] = {}
    groups = []
    delays = []
    sta_only = []
    cases = []
    exceptions = []
    case_symbols = {}
    delay_slots = set()
    delay_clocks = {}
    physical = {"get_ports", "get_pins"}
    for line, text_line in _commands(text):
        try:
            command_word, *words = _words(text_line)
            command = command_word.text
            if command_word.kind != "bare":
                raise ValueError("expected a literal command name")
            if command in {"create_clock", "create_generated_clock"}:
                if command == "create_clock":
                    opts, args = _arguments(words, {"-name", "-period", "-waveform"})
                    if len(args) > 1:
                        raise ValueError("expected at most one clock target")
                    target = _one_object(args[0], objects, clocks, physical) if args else None
                    if "-name" in opts or target is None:
                        name = _name(_required(opts, "-name"))
                    else:
                        name = target.name
                    period = _number(_required(opts, "-period"))
                    if period <= 0:
                        raise ValueError("clock period must be positive")
                    waveform = None
                    if "-waveform" in opts:
                        word = opts["-waveform"][0]
                        parts = word.text.split() if word.kind != "selector" else []
                        if len(parts) != 2:
                            raise ValueError("expected two waveform edges")
                        rise, fall = (_number(_Word(part)) for part in parts)
                        if not 0 <= rise < fall < period:
                            raise ValueError("waveform requires 0 <= rise < fall < period")
                        waveform = (rise, fall)
                    clock = Clock(name, line, target, period, waveform)
                else:
                    opts, args = _arguments(words, {"-name", "-source", "-master_clock",
                                                    "-divide_by", "-multiply_by"}, {"-invert"})
                    if len(args) != 1:
                        raise ValueError("expected one generated-clock target")
                    name = _name(_required(opts, "-name"))
                    target = _one_object(args[0], objects, clocks, physical)
                    source = _one_object(_required(opts, "-source"), objects, clocks, physical)
                    if source.symbol == target.symbol:
                        raise ValueError("generated-clock source and target are identical")
                    factors = {"-divide_by", "-multiply_by"} & opts.keys()
                    if len(factors) != 1:
                        raise ValueError("expected one generated-clock divide or multiply factor")
                    master = None
                    if "-master_clock" in opts:
                        refs = _select(opts["-master_clock"][0], objects, clocks,
                                       {"get_clocks"}, "get_clocks")
                        if len(refs) != 1:
                            raise ValueError("expected one master clock")
                        master = refs[0].name
                        if clocks[master].target is None:
                            raise ValueError("a virtual clock cannot be the physical master")
                    divide = _positive_integer(opts["-divide_by"][0]) if "-divide_by" in opts else 1
                    multiply = (_positive_integer(opts["-multiply_by"][0])
                                if "-multiply_by" in opts else 1)
                    clock = Clock(name, line, target, source=source, master=master,
                                  divide_by=divide, multiply_by=multiply, invert="-invert" in opts)
                if clock.name in clocks:
                    raise ValueError(f"duplicate clock declaration {clock.name!r}")
                if target and target.symbol in targets:
                    raise ValueError(f"multiple clocks on {target.name!r}; -add is unsupported")
                clocks[clock.name] = clock
                if target:
                    targets[target.symbol] = clock.name
            elif command == "set_clock_groups":
                kinds = {"-asynchronous", "-logically_exclusive", "-physically_exclusive"}
                opts, args = _arguments(words, {"-group", "-name"}, kinds, {"-group"})
                selected = kinds & opts.keys()
                if args or len(selected) != 1 or len(opts.get("-group", ())) < 2:
                    raise ValueError("expected one group relationship and at least two explicit -group options")
                resolved = tuple(tuple(ref.name for ref in _select(word, objects, clocks,
                                       {"get_clocks"}, "get_clocks")) for word in opts["-group"])
                names = [name for group in resolved for name in group]
                if len(names) != len(set(names)):
                    raise ValueError("overlapping clock groups")
                name = _name(opts["-name"][0]) if "-name" in opts else None
                groups.append(ClockGroup(line, resolved, next(iter(selected))[1:], name))
            elif command in {"set_false_path", "set_max_delay", "set_multicycle_path"}:
                flags = ({"-setup", "-hold"} if command == "set_false_path" else
                         {"-setup", "-hold", "-start", "-end"} if command == "set_multicycle_path" else
                         {"-datapath_only", "-ignore_clock_latency"})
                opts, args = _arguments(words, {"-from", "-to"}, flags)
                sources, destinations = (tuple(ref.name for ref in _select(_required(opts, end),
                                         objects, clocks, {"get_clocks"})) for end in ("-from", "-to"))
                value = None
                if command == "set_false_path":
                    if args:
                        raise ValueError("false path requires explicit clock endpoints and no positional value")
                elif len(args) != 1:
                    raise ValueError("expected one explicit exception value")
                elif command == "set_multicycle_path":
                    if ({"-setup", "-hold"} <= opts.keys() or {"-start", "-end"} <= opts.keys()
                            or args[0].kind == "selector" or not re.fullmatch(r"[0-9]+", args[0].text)):
                        raise ValueError("expected one integer multicycle value and compatible flags")
                    value = int(args[0].text)
                    if not value and "-hold" not in opts:
                        raise ValueError("setup multicycle value must be positive")
                else:
                    value = _number(args[0])
                    if value < 0 or flags <= opts.keys():
                        raise ValueError("expected a nonnegative max delay and compatible flags")
                exceptions.append(TimingException(line, command, sources, destinations, value,
                                                  tuple(sorted(flags & opts.keys()))))
            elif command in {"set_input_delay", "set_output_delay"}:
                opts, args = _arguments(words, {"-clock"}, {"-min", "-max"})
                if len(args) != 2 or {"-min", "-max"} <= opts.keys():
                    raise ValueError("expected a delay, a port selector and at most one min/max option")
                clock_refs = _select(_required(opts, "-clock"), objects, clocks,
                                              {"get_clocks"}, "get_clocks")
                if len(clock_refs) != 1:
                    raise ValueError("expected exactly one delay reference clock")
                clock_name = clock_refs[0].name
                direction = "input" if command == "set_input_delay" else "output"
                ports = _select(args[1], objects, clocks, {"get_ports"})
                value = _number(args[0])
                bound = "min" if "-min" in opts else "max" if "-max" in opts else "both"
                for port in ports:
                    if port.direction not in ({"In", "InOut"} if direction == "input" else {"Out", "InOut"}):
                        raise ValueError(f"wrong direction for {command}: {port.name}")
                    key = (direction, port.name)
                    if delay_clocks.setdefault(key, clock_name) != clock_name:
                        raise ValueError(f"conflicting delay reference clocks for {port.name}")
                    for endpoint in ("min", "max") if bound == "both" else (bound,):
                        slot = (direction, port.name, endpoint)
                        if slot in delay_slots:
                            raise ValueError(f"overlapping delay declaration for {port.name}; "
                                             "-add_delay is unsupported")
                        delay_slots.add(slot)
                delays.append(IoDelay(line, direction, clock_name, bound, value, ports))
            elif command == "set_case_analysis":
                if len(words) != 2 or words[0].kind == "selector" or words[0].text not in {"0", "1"}:
                    raise ValueError("expected a literal 0 or 1 and an explicit port/pin selector")
                value = int(words[0].text)
                refs = _select(words[1], objects, clocks, physical)
                for ref in refs:
                    if case_symbols.setdefault(ref.symbol, value) != value:
                        raise ValueError(f"conflicting case values for {ref.name}")
                cases.append(CaseAssignment(line, value, refs))
            elif command in {"set_clock_uncertainty", "set_input_transition", "set_load"}:
                if len(words) != 2:
                    raise ValueError("expected a value and an explicit object selector")
                value = _number(words[0])
                if value < 0:
                    raise ValueError("STA-only value must be nonnegative")
                allowed = {"get_clocks"} if command == "set_clock_uncertainty" else {"get_ports"}
                refs = _select(words[1], objects, clocks, allowed)
                sta_only.append(StaDirective(line, command, value, refs))
            else:
                raise ValueError(f"unsupported command {command!r}")
        except ValueError as exc:
            raise ValueError(f"SDC line {line}: {exc}") from exc
    return Constraints(tuple(clocks.values()), tuple(groups), tuple(delays), tuple(sta_only), tuple(cases), tuple(exceptions))


def _apply_case_analysis(constraints: Constraints, design: Design) -> tuple[dict, list[str]]:
    """Resolve scalar input assumptions and select only directly guarded event muxes.

    Each run starts from observed wiring. No data/control dependency is removed,
    and combinational clock/reset logic remains subject to transition review.
    """
    design.mode_event_wires.clear()
    values = {}
    assignments = []
    diagnostics = []
    for case in constraints.cases:
        for ref in case.targets:
            root, bit, inverted = design.event_root(ref.symbol)
            if root not in design.inputs or bit is not None or not _scalar(design.types.get(root)):
                diagnostics.append(f"SDC line {case.line}: case target {ref.name} is not a resolved scalar input")
                assignments.append({"target": ref.name, "value": case.value, "status": "UNRESOLVED"})
                continue
            value = case.value ^ int(inverted)
            if values.setdefault(root, value) != value:
                raise ValueError(f"SDC line {case.line}: conflicting case values at input {design.inputs[root]}")
            assignments.append({"target": ref.name, "value": case.value, "status": "BOUND_INPUT",
                                "input": design.inputs[root], "input_value": value})
    selected = {}
    used = set()
    # Traverse event cones only, not the entire combinational data graph.
    pending = ([event for reg in design.registers.values()
                for event in (reg.clock, reg.reset, reg.synchronous_reset) if event] if values else [])
    seen = set()
    while pending:
        signal = pending.pop()
        if signal in seen or signal in design.inputs or signal in design.registers:
            continue
        seen.add(signal)
        pending.extend(design.links.get(signal, ()))
    for target in sorted(seen & design.event_muxes.keys()):
        selector, level, when_true, when_false = design.event_muxes[target]
        root, bit, inverted = design.event_root(selector)
        if root in values and bit is None:
            selected[target] = when_true if values[root] ^ int(inverted) == level else when_false
            used.add(root)
    design.mode_event_wires.update(selected)
    unapplied = {design.inputs[root]: f"SDC case input {design.inputs[root]} has no supported event mux application"
                 for root in sorted(values.keys() - used)}
    diagnostics.extend(unapplied.values())
    if selected:
        diagnostics.append("SDC stable-mode event mux selection does not establish mode-transition safety")
    return {"scope": "STABLE_EVENT_MUXES" if constraints.cases else "UNCONSTRAINED",
            "assignments": assignments, "unapplied_mux_inputs": unapplied,
            "selected_muxes": [{"target": design.names.get(target, target),
                                "source": design.names.get(source, design.inputs.get(source, source))}
                               for target, source in selected.items()]}, diagnostics


def _generated_binding(clock: Clock, design: Design, observed: dict,
                       physical_roots: dict, periods: dict) -> tuple[dict, str | None]:
    """Resolve declared master/source and target topology, without proving timing."""
    source = design.event_root(clock.source.symbol)
    target = design.event_root(clock.target.symbol)
    result = {"clock": clock.name, "domain": observed.get(target[:2]),
              "status": "UNRESOLVED_GENERATED", "master": clock.master,
              "source_domain": observed.get(source[:2]), "declared_period_ns": None,
              "waveform_status": "NOT_ESTABLISHED"}
    prefix = f"SDC line {clock.line}: generated clock {clock.name}"
    if not source[0]:
        return result, f"{prefix} has an unresolved source root"
    candidates = [name for name, root in physical_roots.items() if root == source]
    if clock.master is not None:
        if clock.master in physical_roots and clock.master not in candidates:
            raise ValueError(f"{prefix} source does not match master {clock.master} root/polarity")
        candidates = [name for name in candidates if name == clock.master]
    if len(candidates) != 1:
        return result, f"{prefix} requires one resolved physical master at its source"
    master = candidates[0]
    result["master"] = master
    try:
        period = periods[master] / clock.multiply_by * clock.divide_by
    except OverflowError as exc:
        raise ValueError(f"{prefix} has an unrepresentable declared period") from exc
    if not math.isfinite(period) or period <= 0:
        raise ValueError(f"{prefix} has an unrepresentable declared period")
    result["declared_period_ns"] = period
    if not result["domain"]:
        return result, f"{prefix} has an unresolved observed target clock root"
    if source[:2] == target[:2]:
        # A transparent connection cannot divide or multiply a clock. Only
        # scalar wiring and a proven inversion can be corroborated here.
        if clock.divide_by != clock.multiply_by or clock.invert != (source[2] != target[2]):
            raise ValueError(f"{prefix} transformation conflicts with observed direct wiring/polarity")
        result.update(status="BOUND_GENERATED_ALIAS", waveform_status="WIRING_ONLY")
        return result, None
    driver = design.registers.get(target[0])
    if (driver is None or not driver.events_complete
            or design.event_root(driver.clock)[:2] != source[:2]):
        return result, f"{prefix} target derivation from its source is not structurally established"
    # A clocked driver is a structural relation, not evidence that the RTL
    # implements the declared ratio, duty cycle, enable or phase in every mode.
    result.update(status="BOUND_GENERATED_REGISTER", waveform_status="DECLARED_ONLY")
    return result, f"{prefix} waveform/ratio requires independent timing or functional verification"


def bind_clock_intent(constraints: Constraints, design: Design, config: dict) -> tuple[dict, dict]:
    """Merge explicit asynchronous pairs over resolved observed clock roots.

    Clock declarations cannot replace reset intent or qualify crossing protection.
    Derived periods are authored timing intent, not automatically synchronous
    relationships. No input-delay-derived launch clocks are inferred.
    """
    mode, diagnostics = _apply_case_analysis(constraints, design)
    observed = {}
    for signal, edge in sorted({(reg.clock, reg.edge) for reg in design.registers.values() if reg.events_complete}):
        root, bit, _ = design.event_root(signal)
        domain, _ = design.domain(signal, edge)
        if root and domain:
            observed[(root, bit)] = domain
    configured = {item["clock"]: item for item in config.get("clock_domains", ())}
    relations = {frozenset(item["clocks"]): item["relation"]
                 for item in config.get("clock_relationships", ())}
    effective = dict(config)
    merged = list(config.get("clock_relationships", ()))
    bound = {}
    physical_roots = {}
    periods = {}
    root_names = {}
    bindings = []
    for clock in constraints.clocks:
        if clock.target is None:
            bindings.append({"clock": clock.name, "domain": None, "status": "VIRTUAL"})
            continue
        root = design.event_root(clock.target.symbol)
        domain = observed.get(root[:2])
        if clock.source is not None:
            binding, diagnostic = _generated_binding(clock, design, observed, physical_roots, periods)
            if diagnostic:
                diagnostics.append(diagnostic)
            if binding["status"] == "UNRESOLVED_GENERATED":
                bindings.append(binding)
                continue
            period = binding["declared_period_ns"]
        else:
            binding = {"clock": clock.name, "domain": domain,
                       "status": "BOUND_PRIMARY" if domain else "UNRESOLVED"}
            if not domain:
                diagnostics.append(f"SDC line {clock.line}: clock {clock.name} "
                                   "does not bind to a resolved observed register clock")
                bindings.append(binding)
                continue
            period = clock.period
        if domain in root_names and binding["status"] != "BOUND_GENERATED_ALIAS":
            raise ValueError(f"SDC line {clock.line}: multiple clock definitions "
                             f"{root_names[domain]} and {clock.name} resolve to {domain}")
        expected = configured.get(domain, {}).get("period_ns")
        if expected is not None and not math.isclose(period, expected, rel_tol=1e-12, abs_tol=0.0):
            raise ValueError(f"SDC line {clock.line}: clock {clock.name} period "
                             f"{period} conflicts with Config {domain} period {expected}")
        root_names.setdefault(domain, clock.name)
        bound[clock.name] = domain
        physical_roots[clock.name] = root
        periods[clock.name] = period
        bindings.append(binding)

    applications = []
    for declaration in constraints.groups:
        if declaration.kind != "asynchronous":
            continue  # Exclusivity is timing intent, not a proven inactive structural path.
        for first, second in combinations(declaration.groups, 2):
            for a, b in product(first, second):
                if a not in bound or b not in bound:
                    applications.append({"line": declaration.line, "clocks": [a, b],
                                         "status": "NOT_APPLIED"})
                    continue
                if bound[a] == bound[b]:
                    raise ValueError(f"SDC line {declaration.line}: asynchronous clocks {a}/{b} "
                                     f"share the observed clock root {bound[a]}")
                domains = sorted((bound[a], bound[b]))
                pair = frozenset(domains)
                previous = relations.get(pair)
                if previous is not None and previous != "asynchronous":
                    raise ValueError(f"SDC line {declaration.line}: asynchronous clocks {a}/{b} "
                                     f"conflict with Config relationship for {' / '.join(domains)}")
                if previous is None:
                    merged.append({"clocks": domains, "relation": "asynchronous"})
                    relations[pair] = "asynchronous"
                applications.append({"line": declaration.line, "clocks": [a, b],
                                     "domains": domains,
                                     "status": "ADDED" if previous is None else "CONFIRMED"})
    effective["clock_relationships"] = merged
    return effective, {"declarations": asdict(constraints), "bindings": bindings,
                       "relationships": applications, "diagnostics": diagnostics,
                       "scope": "OBSERVED_CLOCK_RELATIONSHIPS", "time_unit": "ns", "mode": mode}


def _audit_exceptions(data: dict, details: dict, design: Design) -> None:
    """Index observed crossings by clock pair and audit directives without reclassification.

    This is not STA path matching: a missing CDC/RDC observation does not mean
    that a timing exception is empty, correct, or safe. RDC matches use the
    endpoints' clock domains, never their reset-domain names.
    """
    declarations = details["declarations"]
    groups, exceptions = declarations["groups"], declarations["exceptions"]
    if not groups and not exceptions:
        return
    bound = {item["clock"]: item["domain"] for item in details["bindings"]
             if item["status"].startswith("BOUND_")}
    by_name = defaultdict(list)
    observed = defaultdict(list)
    unmapped = 0
    if any(check["id"] in {"RDC-009", "RDC-010"} for check in data.get("checks", ())):
        for reg in design.registers.values():
            by_name[reg.name].append(design.domain(reg.clock, reg.edge)[0] if reg.events_complete else "")
    for check in data.get("checks", ()):
        if check["id"] not in {"CDC-004", "RDC-009", "RDC-010"}:
            continue
        for item in check["findings"]:
            if check["id"] == "CDC-004":
                source, destination = item["source_domain"][0], item["destination_domain"][0]
            else:
                src = by_name[item["source"]["name"]]
                dst = by_name[item["destination"]["name"]]
                source, destination = (src[0] if len(src) == 1 else "", dst[0] if len(dst) == 1 else "")
            if source and destination:
                observed[source, destination].append(item)
            else:
                unmapped += 1
    audit = []

    def record(line, command, pairs, cuts_timing):
        """Match one declared directional pair, retaining the structural assessment."""
        for a, b in pairs:
            row = {"line": line, "command": command, "clocks": [a, b],
                   "domains": [bound.get(a), bound.get(b)], "status": "UNRESOLVED_CLOCK_BINDING"}
            if a in bound and b in bound:
                matches = observed.get((bound[a], bound[b]), ())
                row.update(status="OBSERVED_CROSSINGS" if matches else "NO_OBSERVED_CROSSING",
                           assessment_counts=dict(sorted(Counter(item.get("assessment", item["status"])
                                                               for item in matches).items())),
                           protection_counts=dict(sorted(Counter(item.get("protection", "UNKNOWN")
                                                               for item in matches).items())))
                for item in matches:
                    lines = item.setdefault("sdc_exception_lines", [])
                    if line not in lines:
                        lines.append(line)
                        lines.sort()
                if cuts_timing and row["protection_counts"].get("TIMED_PATH"):
                    details["diagnostics"].append(f"SDC line {line}: timing exception {a} -> {b} may cut checks "
                                                  "on an observed timed path; review independent timing intent")
            audit.append(row)

    for group in groups:
        pairs = ((a, b) for left, right in combinations(group["groups"], 2)
                 for source, destination in ((left, right), (right, left)) for a, b in product(source, destination))
        record(group["line"], f"set_clock_groups -{group['kind']}", pairs, True)
    for exception in exceptions:
        record(exception["line"], exception["command"], product(exception["from_clocks"], exception["to_clocks"]),
               exception["command"] == "set_false_path")
    if unmapped:
        details["diagnostics"].append(f"SDC exception audit cannot bind clock domains for {unmapped} observed crossings")
    if any(row["status"] == "UNRESOLVED_CLOCK_BINDING" for row in audit):
        details["diagnostics"].append("SDC exception audit has unresolved clock bindings")
    details["exception_audit"] = {"scope": "OBSERVED_CROSSING_CLOCK_PAIRS_ONLY", "unmapped_crossings": unmapped,
                                  "pairs": sorted(audit, key=lambda row: (row["line"], row["clocks"]))}


def attach_sdc_result(data: dict, details: dict, design: Design) -> None:
    """Record constraint coverage gaps without weakening structural findings."""
    _audit_exceptions(data, details, design)
    data["sdc"] = details
    data["limitations"] = sorted(set(data["limitations"]) | set(details["diagnostics"]))
    if details["diagnostics"] and data["technical_status"] == "PASS":
        data["technical_status"] = "REVIEW"
