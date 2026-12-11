"""Technology mapping algorithms recovered from the authored synthesis reference."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from flexsoc.templates.engine import templates

SYNTHESIS_PROFILES = (
    "area0", "area1", "area2", "area3",
    "delay0", "delay1", "delay2", "delay3", "delay4",
)


_YOSYS_SEQ_PORTS: dict[str, dict[str, str | None]] = {
    "$dff": {"clock": "CLK", "data": "D", "async": None, "sync": None, "async_value": None, "async_value_param": None, "async_polarity": None},
    "$dffe": {"clock": "CLK", "data": "D", "async": None, "sync": None, "async_value": None, "async_value_param": None, "async_polarity": None},
    "$adff": {"clock": "CLK", "data": "D", "async": "ARST", "sync": None, "async_value": None, "async_value_param": "ARST_VALUE", "async_polarity": "ARST_POLARITY"},
    "$adffe": {"clock": "CLK", "data": "D", "async": "ARST", "sync": None, "async_value": None, "async_value_param": "ARST_VALUE", "async_polarity": "ARST_POLARITY"},
    "$aldff": {"clock": "CLK", "data": "D", "async": "ALOAD", "sync": None, "async_value": "AD", "async_value_param": None, "async_polarity": "ALOAD_POLARITY"},
    "$aldffe": {"clock": "CLK", "data": "D", "async": "ALOAD", "sync": None, "async_value": "AD", "async_value_param": None, "async_polarity": "ALOAD_POLARITY"},
    "$sdff": {"clock": "CLK", "data": "D", "async": None, "sync": "SRST", "async_value": None, "async_value_param": None, "async_polarity": None},
    "$sdffe": {"clock": "CLK", "data": "D", "async": None, "sync": "SRST", "async_value": None, "async_value_param": None, "async_polarity": None},
    "$sdffce": {"clock": "CLK", "data": "D", "async": None, "sync": "SRST", "async_value": None, "async_value_param": None, "async_polarity": None},
}


_YOSYS_KEEP_ONE = "00000000000000000000000000000001"


@dataclass(frozen=True, slots=True)
class ClockGateCell:
    """One positive-edge integrated clock-gating cell described by Liberty."""

    name: str
    clock_pin: str
    enable_pin: str
    output_pin: str
    test_pin: str | None
    tie_lo_pins: tuple[str, ...]
    area: float


class SynthesisAlgorithms:
    """Preserve authored reset, clock gate and ABC optimization behavior."""

    @staticmethod
    def _json_bits(cell: dict, port: str | None) -> tuple[int | str, ...]:
        """Read a cell connection as an ordered signal-bit tuple."""
        if port is None:
            return ()
        return tuple(cell.get("connections", {}).get(port, ()))


    @staticmethod
    def _json_parameter_bool(cell: dict, name: str | None) -> str | None:
        """Decode a defined boolean Yosys parameter."""
        if name is None:
            return None
        value = cell.get("parameters", {}).get(name)
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        return "high" if text[-1] == "1" else "low"


    @staticmethod
    def _json_constant_bits(bits: tuple[int | str, ...]) -> bool:
        """Return True when a Yosys JSON signal is a fully defined constant."""

        return bool(bits) and all(bit in {"0", "1"} for bit in bits)


    @staticmethod
    def _json_parameter_bits(cell: dict, name: str | None) -> tuple[str, ...]:
        """Return a fully defined binary Yosys parameter value as bits."""

        if name is None:
            return ()
        value = cell.get("parameters", {}).get(name)
        if value is None:
            return ()
        text = str(value).strip()
        if not text or any(bit not in {"0", "1"} for bit in text):
            return ()
        return tuple(text)


    @staticmethod
    def _json_async_value(cell: dict, spec: dict[str, str | None]) -> tuple[int | str, ...]:
        """Return the asynchronous reset/load value encoded by one Yosys cell."""

        port = spec.get("async_value")
        if port is not None:
            return SynthesisAlgorithms._json_bits(cell, port)
        return SynthesisAlgorithms._json_parameter_bits(cell, spec.get("async_value_param"))


    @staticmethod
    def _json_async_reset_like(cell: dict, spec: dict[str, str | None]) -> bool:
        """Return whether the cell's asynchronous control has reset semantics.

        ``$adff``/``$adffe`` are reset cells by construction. ``$aldff`` and
        ``$aldffe`` are more general asynchronous-load cells, so FlexSoC only
        treats them as reset-like when the asynchronous data is a fully defined
        constant. This excludes functional asynchronous loads whose AD input
        carries live data.
        """

        async_port = spec["async"]
        if async_port is None:
            return False
        async_value_port = spec.get("async_value")
        if async_value_port is None:
            return True
        return SynthesisAlgorithms._json_constant_bits(SynthesisAlgorithms._json_bits(cell, async_value_port))


    @staticmethod
    def _json_simple_signal_graph(cells: dict[str, dict]) -> tuple[
        dict[int | str, tuple[int | str, bool]],
        dict[int | str, tuple[int | str, ...]],
    ]:
        """Return backward/forward edges for scalar buffer/inverter logic.

        Reset polarity adaptation commonly lowers to ``$logic_not`` before the
        sequential cell. These edges are safe to traverse for reset ancestry and
        fanout because they contain no state or dynamic gating.
        """

        transparent = {"$buf", "$pos", "$_BUF_"}
        inverting = {"$not", "$logic_not", "$_NOT_"}
        backward: dict[int | str, tuple[int | str, bool]] = {}
        forward_sets: dict[int | str, set[int | str]] = {}
        for cell in cells.values():
            typ = str(cell.get("type", ""))
            if typ not in transparent | inverting:
                continue
            a = SynthesisAlgorithms._json_bits(cell, "A")
            y = SynthesisAlgorithms._json_bits(cell, "Y")
            # $logic_not is a reduction for vector A, so only scalar use is a
            # simple inverter. $not/$buf/$pos are bitwise and may be paired.
            if typ == "$logic_not" and (len(a) != 1 or len(y) != 1):
                continue
            if len(a) != len(y) or not a:
                continue
            invert = typ in inverting
            for src, dst in zip(a, y):
                backward[dst] = (src, invert)
                forward_sets.setdefault(src, set()).add(dst)
        forward = {bit: tuple(sorted(bits, key=str)) for bit, bits in forward_sets.items()}
        return backward, forward


    @staticmethod
    def _json_control_signature(
        bit: int | str,
        polarity: str | None,
        backward: dict[int | str, tuple[int | str, bool]],
    ) -> tuple[int | str, str | None]:
        """Normalize one control through pure buffer/inverter ancestry."""

        current = bit
        active = polarity
        seen: set[int | str] = set()
        while current not in seen and current in backward:
            seen.add(current)
            current, invert = backward[current]
            if invert and active in {"low", "high"}:
                active = "high" if active == "low" else "low"
        return current, active


    @staticmethod
    def _json_reachable_simple_bits(
        bit: int | str,
        forward: dict[int | str, tuple[int | str, ...]],
    ) -> set[int | str]:
        """Return bits reachable through only simple buffer/inverter logic."""

        reachable = {bit}
        pending = [bit]
        while pending:
            current = pending.pop()
            for nxt in forward.get(current, ()):
                if nxt in reachable:
                    continue
                reachable.add(nxt)
                pending.append(nxt)
        return reachable


    @staticmethod
    def reset_distribution_cells(design: dict, top: str) -> tuple[str, ...]:
        """Return reset-release FFs that must remain structurally distinct.

        Recognition is name-, design-, and PDK-independent. A reset-release stage
        is a scalar asynchronously reset/load sequential cell. The first stage has
        a constant normal D value different from its constant asynchronous value;
        later stages consume the previous stage Q while sharing clock, reset root,
        effective polarity, and asynchronous value.

        Buffer/inverter-only paths are normalized so frontend polarity adaptation
        (for example active-low reset lowered as active-high ``ALOAD`` behind a
        ``$logic_not``) does not change reset identity. A chain is retained only
        when its terminal Q reaches a reset-like control of another sequential cell
        through buffer/inverter-only logic. Dynamic gating and functional async
        loads are deliberately excluded.
        """

        modules = design.get("modules", {})
        if top not in modules:
            raise ValueError(f"top module not found in pre-synthesis JSON: {top}")
        cells = modules[top].get("cells", {})
        backward, forward = SynthesisAlgorithms._json_simple_signal_graph(cells)

        seq: dict[str, dict] = {}
        q_driver: dict[int | str, str] = {}
        for name, cell in cells.items():
            spec = _YOSYS_SEQ_PORTS.get(str(cell.get("type", "")))
            if spec is None:
                continue
            clk = SynthesisAlgorithms._json_bits(cell, spec["clock"])
            data = SynthesisAlgorithms._json_bits(cell, spec["data"])
            q = SynthesisAlgorithms._json_bits(cell, "Q")
            async_bits = SynthesisAlgorithms._json_bits(cell, spec["async"])
            if len(clk) != 1 or len(data) != 1 or len(q) != 1:
                continue
            if not SynthesisAlgorithms._json_async_reset_like(cell, spec) or len(async_bits) != 1:
                continue
            polarity = SynthesisAlgorithms._json_parameter_bool(cell, spec["async_polarity"])
            async_value = SynthesisAlgorithms._json_async_value(cell, spec)
            info = {
                "clock": clk[0],
                "data": data[0],
                "q": q[0],
                "control": SynthesisAlgorithms._json_control_signature(async_bits[0], polarity, backward),
                "async_value": async_value,
            }
            seq[name] = info
            q_driver[q[0]] = name

        stages: set[str] = set()
        parent: dict[str, str] = {}
        changed = True
        while changed:
            changed = False
            for name, item in seq.items():
                if name in stages:
                    continue
                reset_value = item["async_value"]
                if (
                    len(reset_value) == 1
                    and item["data"] in {"0", "1"}
                    and item["data"] != reset_value[0]
                ):
                    stages.add(name)
                    changed = True
                    continue
                parent_name = q_driver.get(item["data"])
                parent_item = seq.get(parent_name or "")
                if parent_name not in stages or parent_item is None:
                    continue
                if (
                    parent_item["clock"] != item["clock"]
                    or parent_item["control"] != item["control"]
                    or parent_item["async_value"] != item["async_value"]
                ):
                    continue
                stages.add(name)
                parent[name] = parent_name
                changed = True

        reset_consumers: set[int | str] = set()
        for cell in cells.values():
            spec = _YOSYS_SEQ_PORTS.get(str(cell.get("type", "")))
            if spec is None:
                continue
            if SynthesisAlgorithms._json_async_reset_like(cell, spec):
                reset_consumers.update(SynthesisAlgorithms._json_bits(cell, spec["async"]))
            reset_consumers.update(SynthesisAlgorithms._json_bits(cell, spec["sync"]))

        endpoints = {
            name
            for name in stages
            if SynthesisAlgorithms._json_reachable_simple_bits(seq[name]["q"], forward) & reset_consumers
        }
        preserve: set[str] = set()
        for name in endpoints:
            current = name
            while current in stages and current not in preserve:
                preserve.add(current)
                current = parent.get(current, "")
        return tuple(sorted(preserve))


    @staticmethod
    def apply_reset_distribution_preservation(source: Path, destination: Path, top: str) -> tuple[str, ...]:
        """Add Yosys ``keep`` only to structurally recognized reset-release cells."""

        design = json.loads(source.read_text(encoding="utf-8"))
        preserved = SynthesisAlgorithms.reset_distribution_cells(design, top)
        cells = design["modules"][top].get("cells", {})
        for name in preserved:
            attrs = cells[name].setdefault("attributes", {})
            attrs["keep"] = _YOSYS_KEEP_ONE
        destination.write_text(json.dumps(design, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return preserved


    @staticmethod
    def apply_async_sequential_preservation(source: Path, destination: Path, top: str) -> tuple[str, ...]:
        """Fallback: preserve all asynchronously controlled sequential cells.

        This deliberately broad backend-only policy is used only when structural
        reset-distribution recognition returns no cells.  It is conservative for
        optimization, but keeps functional RTL free of synthesis attributes and
        provides a deterministic way to validate reset fanout partitioning.
        """

        design = json.loads(source.read_text(encoding="utf-8"))
        modules = design.get("modules", {})
        if top not in modules:
            raise ValueError(f"top module not found in pre-synthesis JSON: {top}")
        cells = modules[top].get("cells", {})
        async_types = {"$adff", "$adffe", "$aldff", "$aldffe"}
        preserved = tuple(sorted(
            name for name, cell in cells.items()
            if str(cell.get("type", "")) in async_types
        ))
        for name in preserved:
            attrs = cells[name].setdefault("attributes", {})
            attrs["keep"] = _YOSYS_KEEP_ONE
        destination.write_text(json.dumps(design, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return preserved


    @staticmethod
    def _matching_brace(text: str, start: int) -> int:
        """Return the matching closing brace while ignoring strings and comments."""

        depth = 0
        quote = False
        escape = False
        line_comment = False
        block_comment = False
        i = start
        while i < len(text):
            ch = text[i]
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if line_comment:
                if ch == "\n":
                    line_comment = False
                i += 1
                continue
            if block_comment:
                if ch == "*" and nxt == "/":
                    block_comment = False
                    i += 2
                else:
                    i += 1
                continue
            if quote:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    quote = False
                i += 1
                continue
            if ch == "/" and nxt == "/":
                line_comment = True
                i += 2
                continue
            if ch == "/" and nxt == "*":
                block_comment = True
                i += 2
                continue
            if ch == '"':
                quote = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        raise ValueError("unterminated Liberty group")


    @staticmethod
    def _liberty_groups(text: str, keyword: str):
        """Yield ``(name, body)`` for named Liberty groups of one kind."""

        pattern = re.compile(rf"\b{re.escape(keyword)}\s*\(\s*(?:\"([^\"]+)\"|([^\s)]+))\s*\)\s*\{{")
        pos = 0
        while True:
            match = pattern.search(text, pos)
            if match is None:
                return
            brace = text.find("{", match.start())
            end = SynthesisAlgorithms._matching_brace(text, brace)
            yield (match.group(1) or match.group(2), text[brace + 1:end])
            pos = end + 1


    @staticmethod
    def _liberty_attr(body: str, name: str) -> str | None:
        """Read one scalar Liberty attribute from a group body."""
        match = re.search(rf"\b{re.escape(name)}\s*:\s*(?:\"([^\"]*)\"|([^;\s]+))\s*;", body)
        if match is None:
            return None
        return match.group(1) if match.group(1) is not None else match.group(2)


    @staticmethod
    def select_clock_gate_cell(liberty: Path) -> ClockGateCell:
        """Select a positive-edge ICG generically from Liberty metadata.

        The priority mirrors Yosys' native ``clockgate -liberty`` policy used by
        FlexSoC probes: prefer cells requiring fewer auxiliary low ties, then the
        smaller-area implementation.  No PDK cell or pin name is encoded here.
        """

        text = liberty.read_text(encoding="utf-8", errors="replace")
        candidates: list[tuple[tuple[int, float, str], ClockGateCell]] = []
        for cell_name, cell_body in SynthesisAlgorithms._liberty_groups(text, "cell"):
            kind = (SynthesisAlgorithms._liberty_attr(cell_body, "clock_gating_integrated_cell") or "").lower()
            if not kind.startswith("latch_posedge"):
                continue
            clock_pin = enable_pin = output_pin = test_pin = None
            input_pins: list[str] = []
            for pin_name, pin_body in SynthesisAlgorithms._liberty_groups(cell_body, "pin"):
                direction = (SynthesisAlgorithms._liberty_attr(pin_body, "direction") or "").lower()
                if direction == "input":
                    input_pins.append(pin_name)
                if (SynthesisAlgorithms._liberty_attr(pin_body, "clock_gate_clock_pin") or "").lower() == "true":
                    clock_pin = pin_name
                if (SynthesisAlgorithms._liberty_attr(pin_body, "clock_gate_enable_pin") or "").lower() == "true":
                    enable_pin = pin_name
                if (SynthesisAlgorithms._liberty_attr(pin_body, "clock_gate_out_pin") or "").lower() == "true":
                    output_pin = pin_name
                if (SynthesisAlgorithms._liberty_attr(pin_body, "clock_gate_test_pin") or "").lower() == "true":
                    test_pin = pin_name
            if not (clock_pin and enable_pin and output_pin):
                continue
            role_inputs = {clock_pin, enable_pin}
            if test_pin:
                role_inputs.add(test_pin)
            tie_lo = tuple(pin for pin in input_pins if pin not in role_inputs)
            try:
                area = float(SynthesisAlgorithms._liberty_attr(cell_body, "area") or "inf")
            except ValueError:
                area = float("inf")
            cell = ClockGateCell(
                cell_name, clock_pin, enable_pin, output_pin, test_pin, tie_lo, area,
            )
            # Yosys prefers ICGs needing fewer tied-low auxiliary/test inputs.
            low_ties = len(tie_lo) + (1 if test_pin else 0)
            candidates.append(((low_ties, area, cell_name), cell))
        if not candidates:
            raise ValueError(f"Liberty has no positive-edge integrated clock-gating cell: {liberty}")
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]


    @staticmethod
    def render_clock_gate_techmap(cell: ClockGateCell) -> str:
        """Map the readable RTL ``prim_clk_gate`` abstraction to one Liberty ICG."""

        connections: list[tuple[str, str]] = [
            (cell.clock_pin, "clk_i"),
            (cell.enable_pin, "en_i" if cell.test_pin else "gate_en"),
            (cell.output_pin, "clk_o"),
        ]
        if cell.test_pin:
            connections.append((cell.test_pin, "test_en_i"))
        connections.extend((pin, "1'b0") for pin in cell.tie_lo_pins)
        rendered = "\n".join(
            f"    .{pin} ({signal}){',' if index + 1 < len(connections) else ''}"
            for index, (pin, signal) in enumerate(connections)
        )
        return templates.render(
            "syn/yosys/clock_gate_map.v.j2",
            cell_name=cell.name,
            needs_gate_en=not cell.test_pin,
            connections=rendered,
        )


    @staticmethod
    def _validate_profile(opt: str) -> str:
        """Return a canonical synthesis profile or reject an unknown value."""

        profile = opt.strip().lower()
        if profile not in SYNTHESIS_PROFILES:
            choices = ", ".join(SYNTHESIS_PROFILES)
            raise ValueError(f"TARGET_OPT must be one of: {choices}")
        return profile


    @staticmethod
    def _abc_command_comment(command: str) -> str:
        """Explain one generated ABC command in plain synthesis terms."""

        if command == "strash":
            return "Convert the current logic network to a structurally hashed AIG."
        if command == "dch":
            return "Compute don't-care information so later optimization can simplify more logic."
        if command == "balance":
            return "Balance AIG depth to shorten long Boolean logic chains."
        if command == "rewrite":
            return "Rewrite local AIG cones to reduce logic while preserving function."
        if command == "rewrite -z":
            return "Rewrite again allowing zero-cost moves that can expose later improvements."
        if command == "refactor":
            return "Refactor larger logic cones into alternative equivalent structures."
        if command.startswith("resub -K "):
            return "Resubstitute logic using bounded cuts to remove redundant nodes."
        if command == "map -a":
            return "Map to standard cells with area as the primary optimization objective."
        if command.startswith("map -B "):
            return "Map to standard cells with an explicit delay-weight bias."
        if command.startswith("map -D "):
            return "Map to standard cells against the explicit delay target in picoseconds."
        if command == "topo":
            return "Recompute topological order before timing-driven sizing and buffering."
        if command == "stime -c":
            return "Recompute mapped-network timing using the active library constraints."
        if command.startswith("buffer -c -N "):
            return "Insert timing-aware buffers and cap each buffered branch at the requested fanout."
        if command == "upsize -c":
            return "Upsize timing-critical cells while honoring the active constraints."
        if command.startswith("upsize "):
            return "Upsize timing-critical cells toward the explicit delay target in picoseconds."
        if command == "dnsize -c":
            return "Recover area by downsizing cells while honoring the active constraints."
        if command.startswith("dnsize "):
            return "Recover area while preserving the explicit delay target in picoseconds."
        if command == "stime -p":
            return "Print final mapped timing so the synthesis log records the achieved delay."
        if command == "print_stats -m":
            return "Print final mapped network statistics for area/profile comparison."
        return f"Run ABC command: {command}."


    @staticmethod
    def abc_script(profile: str, clk_ns: float) -> str:
        """Render one self-documenting ABC optimization profile."""

        profile = SynthesisAlgorithms._validate_profile(profile)
        delay_ps = int(round(clk_ns * 1000.0))
        recipes: dict[str, tuple[str, ...]] = {
            "area0": ("strash", "dch", "balance", "rewrite", "refactor", "rewrite -z", "balance", "dch", "map -a", "topo", "dnsize -c"),
            "area1": ("strash", "dch", "balance", "rewrite", "refactor", "rewrite -z", "balance", "rewrite", "refactor", "rewrite -z", "dch", "map -a", "topo", "dnsize -c"),
            "area2": ("strash", "dch", "balance", "resub -K 6", "rewrite", "refactor", "resub -K 8", "rewrite -z", "balance", "dch", "map -a", "topo", "buffer -c -N 32", "dnsize -c"),
            "area3": ("strash", "dch", "map -B 0.9", "topo", "stime -c", "buffer -c -N 24", "upsize -c", "dnsize -c"),
            "delay0": ("strash", "balance", "rewrite", "refactor", "rewrite -z", "balance", "dch", f"map -D {delay_ps}", "topo", f"upsize {delay_ps}"),
            "delay1": ("strash", "dch", "balance", "rewrite", "refactor", "dch", f"map -D {delay_ps}", "topo", "buffer -c -N 32", f"upsize {delay_ps}", f"dnsize {delay_ps}"),
            "delay2": ("strash", "dch", "balance", "rewrite", "refactor", "rewrite -z", "balance", "dch", f"map -D {delay_ps}", "topo", "stime -c", "buffer -c -N 32", f"upsize {delay_ps}"),
            "delay3": ("strash", "dch", "balance", "rewrite", "refactor", "rewrite -z", "balance", "rewrite", "refactor", "dch", f"map -D {delay_ps}", "topo", "stime -c", "buffer -c -N 24", f"upsize {delay_ps}", f"dnsize {delay_ps}"),
            "delay4": ("strash", "dch", "balance", "rewrite", "refactor", "rewrite -z", "balance", "rewrite", "refactor", "rewrite -z", "dch", f"map -D {delay_ps}", "topo", "stime -c", "buffer -c -N 16", f"upsize {delay_ps}"),
        }
        commands = tuple(
            (SynthesisAlgorithms._abc_command_comment(command), command)
            for command in (*recipes[profile], "stime -p", "print_stats -m")
        )
        return templates.render(
            "syn/abc/profile.abc.j2",
            title=profile.upper().replace("AREA", "AREA ").replace("DELAY", "DELAY "),
            clk_ns=f"{clk_ns:g}",
            delay_ps=delay_ps,
            commands=commands,
        )


    @staticmethod
    def _abc_load_ff(liberty: Path, load: float) -> float:
        """Convert an SDC load in Liberty units to ABC femtofarads."""

        match = re.search(
            r'capacitive_load_unit\s*\(\s*([-+0-9.eE]+)\s*,\s*"?([fpn]f)"?\s*\)',
            liberty.read_text(encoding="utf-8", errors="replace"),
            re.IGNORECASE,
        )
        if not match:
            raise ValueError(f"Liberty capacitive_load_unit is missing or unsupported: {liberty}")
        scale = {"ff": 1.0, "pf": 1e3, "nf": 1e6}[match.group(2).lower()]
        return load * float(match.group(1)) * scale


    @staticmethod
    def render_abc_constraints(driving_cell: str = "", load: float = 10.0) -> str:
        """Render the ABC subset derivable from authored SDC I/O intent."""

        return templates.render(
            "syn/abc/constraints.constr.j2",
            driving_cell=driving_cell.strip(),
            load=f"{load:g}",
        )
