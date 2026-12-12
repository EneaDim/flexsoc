"""Technology mapping algorithms recovered from the authored synthesis reference."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from flexsoc.templates.engine import templates
from flexsoc.tasks.core.pdk.liberty import liberty_groups, liberty_attr

SYNTHESIS_PROFILES = (
    "area0", "area1", "area2", "area3",
    "delay0", "delay1", "delay2", "delay3", "delay4",
    "area4", "area5", "area6", "area7", "area8", "area9",
    "nf0", "nf1", "power0",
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
    def select_clock_gate_cell(liberty: Path) -> ClockGateCell:
        """Select a positive-edge ICG generically from Liberty metadata.

        The priority mirrors Yosys' native ``clockgate -liberty`` policy used by
        FlexSoC probes: prefer cells requiring fewer auxiliary low ties, then the
        smaller-area implementation.  No PDK cell or pin name is encoded here.
        """

        text = liberty.read_text(encoding="utf-8", errors="replace")
        candidates: list[tuple[tuple[int, float, str], ClockGateCell]] = []
        for cell_name, cell_body in liberty_groups(text, "cell"):
            kind = (liberty_attr(cell_body, "clock_gating_integrated_cell") or "").lower()
            if not kind.startswith("latch_posedge"):
                continue
            clock_pin = enable_pin = output_pin = test_pin = None
            input_pins: list[str] = []
            for pin_name, pin_body in liberty_groups(cell_body, "pin"):
                direction = (liberty_attr(pin_body, "direction") or "").lower()
                if direction == "input":
                    input_pins.append(pin_name)
                if (liberty_attr(pin_body, "clock_gate_clock_pin") or "").lower() == "true":
                    clock_pin = pin_name
                if (liberty_attr(pin_body, "clock_gate_enable_pin") or "").lower() == "true":
                    enable_pin = pin_name
                if (liberty_attr(pin_body, "clock_gate_out_pin") or "").lower() == "true":
                    output_pin = pin_name
                if (liberty_attr(pin_body, "clock_gate_test_pin") or "").lower() == "true":
                    test_pin = pin_name
            if not (clock_pin and enable_pin and output_pin):
                continue
            role_inputs = {clock_pin, enable_pin}
            if test_pin:
                role_inputs.add(test_pin)
            tie_lo = tuple(pin for pin in input_pins if pin not in role_inputs)
            try:
                area = float(liberty_attr(cell_body, "area") or "inf")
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
    def abc_script(profile: str, clk_ns: float) -> str:
        """Render the selected package-owned ABC recipe with its clock target."""
        profile = SynthesisAlgorithms._validate_profile(profile)
        return templates.render(f"syn/abc/{profile}.abc.j2", clk_ns=f"{clk_ns:g}",
                                delay_ps=int(round(clk_ns * 1000.0)))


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
