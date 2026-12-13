"""Shared Cocotb drivers, monitors, scoreboard and scenario runtime."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.dv.rtl.functional.scenario import Scenario, StreamExpectation, _value, load_scenario


class Scoreboard:
    """Count actual comparisons and fail at the first mismatching observation."""

    def __init__(self):
        """Initialize counters for one simulation attempt."""
        self.executed = self.failed = self.passed = self.unexpected = 0
        self.pending = {}
        self.registered = {}
        self.completed = {}

    def expect(self, interface: str, frame: StreamExpectation):
        """Register a FIFO frame and return its cumulative completion ticket."""
        from collections import deque
        queue = self.pending.setdefault(interface, deque())
        for index, record in enumerate(frame.records):
            queue.append((dict(record), frame.min_idle_cycles if index == 0 else 0,
                          frame.contiguous and index > 0))
        self.registered[interface] = self.registered.get(interface, 0) + len(frame.records)
        return interface, self.registered[interface]

    def observe(self, interface: str, payload: dict[str, int], idle_cycles: int):
        """Consume exactly one observed transfer, including unexpected/duplicate detection."""
        queue = self.pending.get(interface)
        if not queue:
            self.failed += 1
            self.unexpected += 1
            raise AssertionError(f"{interface}: unexpected output {payload}")
        expected, gap, contiguous = queue.popleft()
        if idle_cycles < gap or (contiguous and idle_cycles):
            self.failed += 1
            raise AssertionError(f"{interface}: invalid frame gap {idle_cycles}")
        if set(payload) != set(expected):
            self.failed += 1
            raise AssertionError(f"{interface}: payload fields differ")
        for name, value in expected.items():
            self.compare(f"{interface}.{name}", payload[name], value)
        self.completed[interface] = self.completed.get(interface, 0) + 1

    def finish(self):
        """Reject every remaining expected transfer; never clear pending silently."""
        missing = {name: len(queue) for name, queue in self.pending.items() if queue}
        if missing:
            self.failed += 1
            raise AssertionError(f"missing output transfers: {missing}")

    def compare(self, name: str, actual: int, expected: int, *, mask: int | None = None):
        """Compare values using an optional register bit mask, never a bus strobe."""
        self.executed += 1
        got, want = (actual, expected) if mask is None else (actual & mask, expected & mask)
        if got != want:
            self.failed += 1
            raise AssertionError(f"{name}: got={got:#x}, expected={want:#x}, mask={mask!r}")
        self.passed += 1

    def metrics(self) -> dict:
        """Expose actual checks and remaining FIFO expectations at completion."""
        return {"passed_checks": self.passed, "failed_checks": self.failed,
                "unexpected_transactions": self.unexpected,
                "pending_transactions": sum(len(queue) for queue in self.pending.values()),
                "completed_transactions": dict(self.completed)}


class CSRDriver:
    """One CSR master per physical window; one outstanding access at a time."""

    def __init__(self, dut, prefix: str, clock, period_ps: int):
        """Bind the actual signal handles and configured clock period."""
        self.dut, self.prefix, self.clock, self.period_ps = dut, prefix, clock, period_ps
        self.busy = False

    def pin(self, name: str):
        """Resolve a flattened protocol signal, failing on a missing binding."""
        return getattr(self.dut, f"{self.prefix}_{name}")

    def put(self, **values: int):
        """Drive named protocol request signals with width checking."""
        for name, value in values.items():
            pin = self.pin(name)
            width = len(pin) if hasattr(pin, "__len__") else 1
            if not 0 <= value < (1 << width):
                raise ValueError(f"{pin._name}: value {value:#x} exceeds signal width")
            pin.value = value

    async def sample_transfer(self, *names: str) -> tuple[int, ...]:
        """Sample stable handshake values just before the next active edge.

        Verilator can expose post-edge values at RisingEdge; ready/valid and
        response data must instead be the values that the RTL actually sees.
        Caller is at the falling edge (or its writable phase).
        """
        from cocotb.triggers import Timer, ReadOnly, RisingEdge
        await Timer(self.period_ps // 2 - 1, unit="ps")
        await ReadOnly()
        values = tuple(int(self.pin(name).value) for name in names)
        await RisingEdge(self.clock)
        return values

    def idle(self):
        """Drive protocol-specific idle values before reset."""
        raise NotImplementedError

    @property
    def width(self) -> int:
        """Return the real data bus width in bits."""
        raise NotImplementedError

    async def read(self, address: int, *, at_edge: bool = False) -> int:
        """Perform a real register read."""
        raise NotImplementedError

    async def write(self, address: int, value: int, *, at_edge: bool = False):
        """Perform a full-width register write."""
        raise NotImplementedError


class RegIfaceDriver(CSRDriver):
    """PULP single-phase valid/ready request and response."""

    @property
    def width(self) -> int:
        """Use the elaborated request data width."""
        return len(self.pin("reg_req_wdata"))

    def idle(self):
        """Deassert valid; initialize every request field."""
        self.put(reg_req_valid=0, reg_req_write=0, reg_req_addr=0,
                 reg_req_wdata=0, reg_req_wstrb=0)

    async def transfer(self, address: int, value: int, write: bool, at_edge: bool) -> int:
        """Hold the request stable until the same-edge ready/error/data response."""
        from cocotb.triggers import FallingEdge, Timer
        if not at_edge:
            await FallingEdge(self.clock)
        self.put(reg_req_valid=1, reg_req_write=int(write), reg_req_addr=address,
                 reg_req_wdata=value, reg_req_wstrb=(1 << len(self.pin("reg_req_wstrb"))) - 1)
        for _ in range(256):
            ready, error, data = await self.sample_transfer("reg_rsp_ready", "reg_rsp_error", "reg_rsp_rdata")
            if ready:
                await Timer(1, unit="ps")
                self.put(reg_req_valid=0)
                if error:
                    raise AssertionError(f"{self.prefix}: reg_iface error at {address:#x}")
                return data
            await FallingEdge(self.clock)
        self.put(reg_req_valid=0)
        raise TimeoutError(f"{self.prefix}: reg_iface ready timeout at {address:#x}")

    async def read(self, address: int, *, at_edge: bool = False) -> int:
        """Read the actual register response."""
        return await self.transfer(address, 0, False, at_edge)

    async def write(self, address: int, value: int, *, at_edge: bool = False):
        """Write the complete register word with all byte lanes enabled."""
        await self.transfer(address, value, True, at_edge)


class TLULDriver(CSRDriver):
    """TL-UL A/D channels with one outstanding source and checked responses."""

    @property
    def width(self) -> int:
        """Use the real TL data width."""
        return len(self.pin("a_data"))

    def idle(self):
        """Hold D ready low until A has been accepted; initialize the request."""
        self.put(a_valid=0, a_opcode=0, a_param=0, a_size=0, a_source=0,
                 a_address=0, a_mask=0, a_data=0, d_ready=0)

    async def transfer(self, address: int, value: int, write: bool, at_edge: bool) -> int:
        """Complete both handshakes and validate the bounced source/size/opcode."""
        from cocotb.triggers import FallingEdge, Timer
        lanes = len(self.pin("a_mask"))
        if lanes * 8 != self.width or lanes & (lanes - 1) or address % lanes:
            raise ValueError(f"{self.prefix}: unsupported or unaligned TL-UL word at {address:#x}")
        size = lanes.bit_length() - 1
        if not at_edge:
            await FallingEdge(self.clock)
        # TileLink protocol encodings, not packed-struct bit offsets.
        self.put(a_valid=1, a_opcode=0 if write else 4, a_param=0, a_size=size,
                 a_source=0, a_address=address, a_mask=(1 << lanes) - 1, a_data=value)
        for _ in range(256):
            (ready,) = await self.sample_transfer("a_ready")
            await FallingEdge(self.clock)
            if ready:
                break
        else:
            self.put(a_valid=0)
            raise TimeoutError(f"{self.prefix}: TL-UL A timeout at {address:#x}")
        self.put(a_valid=0, d_ready=1)
        for _ in range(256):
            valid, opcode, source, returned_size, error, data = await self.sample_transfer(
                "d_valid", "d_opcode", "d_source", "d_size", "d_error", "d_data")
            if valid:
                await Timer(1, unit="ps")
                self.put(d_ready=0)
                if error or opcode != (0 if write else 1) or source != 0 or returned_size != size:
                    raise AssertionError(f"{self.prefix}: TL-UL response error at {address:#x}: "
                                         f"opcode={opcode} source={source} size={returned_size} error={error}")
                return data
            await FallingEdge(self.clock)
        self.put(d_ready=0)
        raise TimeoutError(f"{self.prefix}: TL-UL D timeout at {address:#x}")

    async def read(self, address: int, *, at_edge: bool = False) -> int:
        """Issue Get and consume AccessAckData."""
        return await self.transfer(address, 0, False, at_edge)

    async def write(self, address: int, value: int, *, at_edge: bool = False):
        """Issue PutFullData and consume AccessAck."""
        await self.transfer(address, value, True, at_edge)


class AXILiteDriver(CSRDriver):
    """Use the pinned cocotbext-axi master rather than duplicating five channels."""

    def __init__(self, dut, prefix: str, clock, period_ps: int, reset=None, active_low=True):
        """Bind the standard AXI-Lite signals and actual reset polarity."""
        super().__init__(dut, prefix, clock, period_ps)
        from cocotbext.axi import AxiLiteBus, AxiLiteMaster
        self.master = AxiLiteMaster(AxiLiteBus.from_prefix(dut, prefix + "_axi"), clock,
                                   reset=reset, reset_active_level=not active_low)

    @property
    def width(self) -> int:
        """Use the actual W-channel data width."""
        return len(self.pin("axi_wdata"))

    def idle(self):
        """The library owns AXI channel initialization and reset."""
        # Do not contend with the library's channel workers.

    async def read(self, address: int, *, at_edge: bool = False) -> int:
        """Read a bus word and check the native R response with a bounded wait."""
        from cocotb.triggers import with_timeout, FallingEdge
        if not at_edge:
            await FallingEdge(self.clock)
        response = await with_timeout(self.master.read(address, self.width // 8),
                                      256 * self.period_ps, "ps")
        if int(response.resp) != 0 or len(response.data) != self.width // 8:
            raise AssertionError(f"{self.prefix}: AXI-Lite read error at {address:#x}: {response.resp}")
        return int.from_bytes(response.data, "little")

    async def write(self, address: int, value: int, *, at_edge: bool = False):
        """Write a bus word and check the native B response with a bounded wait."""
        from cocotb.triggers import with_timeout, FallingEdge
        if not at_edge:
            await FallingEdge(self.clock)
        response = await with_timeout(self.master.write(address, value.to_bytes(self.width // 8, "little")),
                                      256 * self.period_ps, "ps")
        if int(response.resp) != 0:
            raise AssertionError(f"{self.prefix}: AXI-Lite write error at {address:#x}: {response.resp}")


class CycleDriver:
    """Drive only the functional pins owned by the caller."""

    def __init__(self, dut):
        """Bind the actual simulation handles."""
        self.dut = dut

    def drive(self, signals: dict[str, int]) -> int:
        """Check every value before driving, including elaborated widths."""
        pins = []
        for name, value in signals.items():
            pin = getattr(self.dut, name)
            width = len(pin) if hasattr(pin, "__len__") else 1
            if not isinstance(value, int) or not 0 <= value < (1 << width):
                raise ValueError(f"{name}: value {value!r} exceeds port width {width}")
            pins.append((pin, value))
        for pin, value in pins:
            pin.value = value
        return len(pins)


@dataclass(frozen=True, slots=True)
class StreamBinding:
    """Bind logical payload fields to an explicit valid/ready boundary."""

    clock: str
    valid: str
    ready: str | None
    fields: dict[str, str]

    def validate_records(self, dut, records):
        """Require complete payloads with values fitting real hardware widths."""
        for record in records:
            if set(record) != set(self.fields):
                raise ValueError(f"{self.valid}: expected payload fields {sorted(self.fields)}")
            for field, value in record.items():
                pin = getattr(dut, self.fields[field])
                width = len(pin) if hasattr(pin, "__len__") else 1
                if not isinstance(value, int) or not 0 <= value < 1 << width:
                    raise ValueError(f"{self.valid}.{field}: value outside {width}-bit field")

    async def sample(self, dut, period_ps: int):
        """Capture stable pre-edge handshake values, then await the transfer edge."""
        from cocotb.triggers import Timer, ReadOnly, RisingEdge
        await Timer(period_ps // 2 - 1, unit="ps")
        await ReadOnly()
        valid = int(getattr(dut, self.valid).value)
        ready = int(getattr(dut, self.ready).value) if self.ready else 1
        payload = ({field: int(getattr(dut, pin).value) for field, pin in self.fields.items()}
                   if valid else {})
        await RisingEdge(getattr(dut, self.clock))
        return valid, ready, payload


class StreamDriver:
    """Single owner of valid and payload; returns only after acceptance."""

    def __init__(self, dut, binding: StreamBinding, period_ps: int):
        """Use the generated stream contract and actual DUT handles."""
        self.dut, self.binding, self.period_ps = dut, binding, period_ps
        self.busy = False
        self.cycle = CycleDriver(dut)

    async def send(self, records) -> int:
        """Drive successive beats with no artificial idle cycles."""
        from cocotb.triggers import FallingEdge
        if self.busy:
            raise RuntimeError(f"concurrent source ownership: {self.binding.valid}")
        self.binding.validate_records(self.dut, records)
        if not records:
            raise ValueError("send requires at least one record")
        self.busy = True
        pin = getattr(self.dut, self.binding.clock)
        valid = getattr(self.dut, self.binding.valid)
        try:
            await FallingEdge(pin)
            for record in records:
                self.cycle.drive({self.binding.fields[k]: v for k, v in record.items()})
                valid.value = 1
                for _ in range(4096):
                    _, ready, _ = await self.binding.sample(self.dut, self.period_ps)
                    if ready:
                        break
                    await FallingEdge(pin)
                else:
                    raise TimeoutError(f"stream {self.binding.valid}: ready timeout")
                await FallingEdge(pin)
            valid.value = 0
            return len(records)
        finally:
            self.busy = False


class StreamSink:
    """Own only ready, leaving passive observation to a separate monitor."""

    def __init__(self, dut, binding: StreamBinding):
        """Bind the output interface's writable ready pin."""
        if binding.ready is None:
            raise ValueError("valid-only stream does not support a sink")
        self.dut, self.binding = dut, binding
        self.busy = False

    async def set_ready(self, ready: bool):
        """Change backpressure on a safe phase of the interface clock."""
        from cocotb.triggers import FallingEdge
        if self.busy:
            raise RuntimeError(f"concurrent sink ownership: {self.binding.ready}")
        self.busy = True
        try:
            await FallingEdge(getattr(self.dut, self.binding.clock))
            getattr(self.dut, self.binding.ready).value = int(ready)
        finally:
            self.busy = False


class StreamMonitor:
    """Observe every transfer independently of source and sink coroutines."""

    def __init__(self, dut, binding: StreamBinding, period_ps: int, *, output: bool):
        """Bind a passive observer to the actual interface."""
        self.dut, self.binding, self.period_ps, self.output = dut, binding, period_ps, output

    async def run(self, name: str, tb):
        """Publish accepted input or observed output from reset through drain."""
        from cocotb.triggers import FallingEdge
        pin = getattr(self.dut, self.binding.clock)
        idle = 0
        while True:
            await FallingEdge(pin)
            phase = tb.phase
            valid, ready, payload = await self.binding.sample(self.dut, self.period_ps)
            if phase == "RESET" or tb.phase == "RESET":
                idle = 0
                continue
            if not valid:
                idle += 1
            elif ready:
                tb.artifacts.record("actual" if self.output else "accepted", name, payload)
                tb.artifacts.event("output_observed" if self.output else "input_accepted",
                                   interface=name, payload=payload)
                if self.output and name not in tb.scenario.ignored_outputs:
                    tb.scoreboard.observe(name, payload, idle)
                if not self.output:
                    queue = tb.requested[name]
                    if not queue or queue.popleft() != payload:
                        raise AssertionError(f"{name}: accepted input differs from requested payload {payload}")
                for queue in tb.observers.get(name, ()):
                    queue.put_nowait(dict(payload))
                tb.transactions += 1
                idle = 0


class RunArtifacts:
    """Export actual simulation data, without creating another Evidence manifest."""

    def __init__(self, root: Path | None, tb):
        """Resolve scalar widths from simulator handles, not guessed constants."""
        self.root = root
        self.widths = {}
        self.index = 0
        for name, monitor in tb.monitors.items():
            self.widths[name] = {}
            for field, pin in monitor.binding.fields.items():
                handle = getattr(tb.dut, pin)
                self.widths[name][field] = len(handle) if hasattr(handle, "__len__") else 1
        if root is not None:
            root.mkdir(parents=True, exist_ok=True)
            from dataclasses import asdict
            scenario = tb.scenario
            (root / "config.json").write_text(json.dumps({
                "scenario": scenario.name, "seed": scenario.seed,
                "rtl_parameters": scenario.rtl_parameters, "model_config": scenario.model_config,
                "clocks_ps": tb.clocks,
                "resets": tb.resets, "csr_config": [asdict(op) for op in scenario.csr_config],
                "requirements": scenario.requirements, "timeout_us": scenario.timeout_us,
                "drain_cycles": scenario.drain_cycles, "ignored_outputs": scenario.ignored_outputs,
                "vectors": {name: {"fields": fields, "encoding": "raw unsigned bit patterns",
                                     "format": "hex" if len(fields) == 1 else "jsonl"}
                            for name, fields in self.widths.items()},
            }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            for name, records in scenario.inputs.items():
                for record in records:
                    self.record("inputs", name, record)

    def record(self, category: str, name: str, record: dict[str, int]):
        """Write scalar records as fixed-width hex, structured records as JSONL."""
        if self.root is None:
            return
        widths = self.widths[name]
        if len(widths) == 1:
            field, width = next(iter(widths.items()))
            line, suffix = format(record[field], f"0{(width + 3) // 4}x"), "vec"
        else:
            line, suffix = json.dumps(record, sort_keys=True), "jsonl"
        path = self.root / category / f"{name}.{suffix}"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")

    def event(self, operation: str, **fields):
        """Append the observed simulation time and operation to an incremental trace."""
        if self.root is None:
            return
        from cocotb.utils import get_sim_time
        with (self.root / "control.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"seq": self.index, "time_ps": int(get_sim_time(unit="ps")),
                                     "op": operation, **fields}, sort_keys=True) + "\n")
        self.index += 1


class Testbench:
    """Bound DUT and native scenario operations; no CLI or stage execution."""

    def __init__(self, dut, scenario: Scenario, *, inputs: tuple[str, ...], outputs: tuple[str, ...],
                 scoreboard: Scoreboard | None = None):
        """Bind the boundary and one scoreboard, with no implicit driver selection."""
        self.dut, self.scenario = dut, scenario
        self.scoreboard = Scoreboard() if scoreboard is None else scoreboard
        self.input_ports, self.outputs = frozenset(inputs), frozenset(outputs)
        self.inputs = scenario.inputs
        self.model_config = scenario.model_config
        self.rtl_parameters = scenario.rtl_parameters
        self.seed = scenario.seed
        self.tickets = {}
        self.clocks, self.resets, self.drivers = {}, {}, {}
        self.csr_clocks, self.sources, self.sinks, self.monitors = {}, {}, {}, {}
        self.cycle = CycleDriver(dut)
        self.workers = []
        self.clock_workers = []
        self.monitor_error = None
        self.monitor_failed = None
        self.csr_locks = {}
        self.owned_pins = set()
        self.requested = {}
        self.observers = {}
        self.cycles = {}
        self.cycle_events = {}
        self.cycle_time = {}
        self.applied = self.transactions = 0
        self.phase = "RESET"
        self.regmap = None
        self.artifacts = None

    @property
    def tb(self) -> Testbench:
        """Compatibility for existing scenarios using ctx.tb; the object is the testbench."""
        return self

    def add_clock(self, signal: str, period_ps: int, driven: bool):
        """Register a driven or observed clock, applying the scenario override."""
        period = self.scenario.clock_periods.get(signal, period_ps)
        if signal in self.clocks or period < 4 or period % 2:
            raise ValueError(f"invalid clock binding: {signal}")
        getattr(self.dut, signal)
        self.clocks[signal] = (period, driven)

    def add_reset(self, name: str, clock: str, signal: str, active_low: bool):
        """Bind reset polarity and domain without driving at construction."""
        if name in self.resets or clock not in self.clocks:
            raise ValueError(f"invalid reset binding: {name}")
        getattr(self.dut, signal)
        self.resets[name] = (clock, signal, active_low)

    def add_csr(self, name: str, driver: CSRDriver, clock: str):
        """Register exactly one concrete master per physical bus prefix."""
        from cocotb.triggers import Lock
        if name in self.drivers or any(item.prefix == driver.prefix for item in self.drivers.values()):
            raise ValueError(f"duplicate CSR master: {name}")
        self.drivers[name], self.csr_clocks[name] = driver, clock
        self.csr_locks[name] = Lock()

    def add_stream(self, name: str, *, direction: str, clock: str, valid: str,
                   ready: str | None, fields: dict[str, str]):
        """Bind one functional interface and its independent passive monitor.

        Input streams own valid/data; output streams own ready only when it
        exists. The monitor observes the actual accepted transfers in both cases.
        """
        if direction not in {"input", "output"} or clock not in self.clocks:
            raise ValueError(f"invalid stream direction or clock: {name}")
        if name in self.monitors:
            raise ValueError(f"duplicate stream binding: {name}")
        binding = StreamBinding(clock, valid, ready, fields)
        period = self.clocks[clock][0]
        if direction == "input":
            self.add_driver(name, StreamDriver(self.dut, binding, period))
        elif ready is not None:
            self.add_sink(name, StreamSink(self.dut, binding))
        self.add_monitor(name, StreamMonitor(self.dut, binding, period,
                                             output=direction == "output"))

    def add_driver(self, name: str, driver: StreamDriver):
        """Claim the valid and payload pins of one functional source."""
        pins = {driver.binding.valid, *driver.binding.fields.values()}
        if name in self.sources or pins & self.owned_pins or not pins <= self.input_ports:
            raise ValueError(f"invalid or conflicting source binding: {name}")
        self.owned_pins.update(pins)
        from collections import deque
        self.sources[name] = driver
        self.requested[name] = deque()

    def add_sink(self, name: str, sink: StreamSink):
        """Claim only ready for the generated reactive sink."""
        pin = sink.binding.ready
        if name in self.sinks or pin in self.owned_pins or pin not in self.input_ports:
            raise ValueError(f"invalid or conflicting sink binding: {name}")
        self.owned_pins.add(pin)
        self.sinks[name] = sink

    def add_monitor(self, name: str, monitor: StreamMonitor):
        """Register passive observation and check the direction of its pins."""
        binding = monitor.binding
        pins = {binding.valid, *binding.fields.values()}
        data_ports = self.outputs if monitor.output else self.input_ports
        ready_ports = self.input_ports if monitor.output else self.outputs
        if (name in self.monitors or binding.clock not in self.clocks or not pins <= data_ports
                or (binding.ready is not None and binding.ready not in ready_ports)):
            raise ValueError(f"invalid monitor binding: {name}")
        self.monitors[name] = monitor

    def validate(self):
        """Validate complete static capabilities before launching any test traffic."""
        self.scenario.validate()
        unknown = set(self.scenario.clock_periods) - set(self.clocks)
        if unknown:
            raise ValueError(f"unbound clock overrides: {sorted(unknown)}")
        for name, records in self.scenario.inputs.items():
            if name not in self.sources:
                raise ValueError(f"unknown source: {name}")
            self.sources[name].binding.validate_records(self.dut, records)
        outputs = {name for name, monitor in self.monitors.items() if monitor.output}
        if set(self.scenario.expected) | set(self.scenario.ignored_outputs) != outputs:
            raise ValueError("every output stream needs an expected (possibly empty/dynamic) or explicit ignore policy")
        for name, frames in self.scenario.expected.items():
            for frame in frames:
                self.monitors[name].binding.validate_records(self.dut, frame.records)
        if not self.clocks or not any(driven for _, driven in self.clocks.values()):
            raise ValueError("testbench needs a driven simulation clock")
        for name, driver in self.sources.items():
            if name not in self.monitors or self.monitors[name].binding != driver.binding:
                raise ValueError(f"missing source monitor: {name}")
        for name, monitor in self.monitors.items():
            if monitor.output and monitor.binding.ready and name not in self.sinks:
                raise ValueError(f"missing output sink: {name}")

    async def initialize(self):
        """Set idle state, assert resets, arm passive observers and start native clocks."""
        import cocotb
        from cocotb.clock import Clock
        for name in self.input_ports:
            getattr(self.dut, name).value = 0
        for _, signal, low in self.resets.values():
            getattr(self.dut, signal).value = int(not low)
        for driver in self.drivers.values():
            driver.idle()
        async def watch(name, monitor):
            """Propagate passive monitor errors to the runner without losing cleanup."""
            try:
                await monitor.run(name, self)
            except Exception as exc:
                if self.monitor_error is None:
                    self.monitor_error = exc
                    self.monitor_failed.set()
        for name, monitor in self.monitors.items():
            self.workers.append(cocotb.start_soon(watch(name, monitor)))
        for signal, (period, driven) in self.clocks.items():
            if driven:
                clock = Clock(getattr(self.dut, signal), period, unit="ps")
                self.clock_workers.append(clock)
                clock.start(start_high=False)
        await self._reset()
        for sink in self.sinks.values():
            await sink.set_ready(True)

    async def _reset(self, selector: str = "all", cycles: int = 5):
        """Assert selected resets; release shared pins after all associated domains."""
        from cocotb.triggers import FallingEdge, RisingEdge, Timer
        import cocotb
        previous = self.phase
        self.phase = "RESET"
        selected = [item for name, item in self.resets.items() if selector in {"all", name, item[1]}]
        if not isinstance(cycles, int) or cycles <= 0:
            raise ValueError("reset requires positive cycles")
        if not selected and selector != "all":
            raise ValueError(f"unknown reset: {selector}")
        # Shared resets must include every associated clock, even for one selected domain.
        signals = {signal for _, signal, _ in selected}
        selected = [item for item in self.resets.values() if item[1] in signals]
        async def hold(clock, signal, active_low):
            """Wait for the requested active edges and a safe release phase."""
            for _ in range(cycles):
                await RisingEdge(getattr(self.dut, clock))
            await FallingEdge(getattr(self.dut, clock))
        for _, signal, low in selected:
            getattr(self.dut, signal).value = int(not low)
        tasks = [cocotb.start_soon(hold(*item)) for item in selected]
        try:
            for task in tasks:
                await task
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
        for _, signal, low in selected:
            getattr(self.dut, signal).value = int(low)
        await Timer(max(period for period, driven in self.clocks.values() if driven) * 8, unit="ps")
        self.phase = previous
        if self.artifacts:
            self.artifacts.event("reset", selector=selector, cycles=cycles)

    def register(self, name: str):
        """Resolve the actual generated Python map and its physical CSR master."""
        if self.regmap is None:
            raise ValueError("scenario requests CSR on a DUT without a register map")
        domain, _, reg = name.rpartition(".")
        domain = domain or self.regmap.PRIMARY_DOMAIN
        if domain not in self.drivers:
            raise ValueError(f"no CSR binding for {domain}")
        return domain, self.drivers[domain], self.regmap.domain(domain).reg(reg)

    async def csr(self, name: str, value: int | None = None, mask: int | None = None, *, at_edge=False):
        """Serialize real accesses including safe masked RMW on each master."""
        domain, driver, register = self.register(name)
        from cocotb.utils import get_sim_time
        requested_at = int(get_sim_time(unit="ps"))
        if at_edge and driver.busy:
            raise RuntimeError(f"timed CSR scheduling conflict: {name}")
        async with self.csr_locks[domain]:
            if at_edge and int(get_sim_time(unit="ps")) != requested_at:
                raise RuntimeError(f"timed CSR scheduling conflict: {name}")
            driver.busy = True
            try:
                full = (1 << driver.width) - 1
                if value is None:
                    if not register.readable:
                        raise ValueError(f"{name}: not readable")
                    actual = await driver.read(register.offset, at_edge=at_edge)
                    self.artifacts.event("csr_read", register=name, address=register.offset, value=actual, phase=self.phase)
                    return actual
                mask = full if mask is None else mask
                _value(value, "CSR value")
                _value(mask, "CSR mask")
                if value & ~full or mask & ~full or not register.writable:
                    raise ValueError(f"{name}: invalid write access/value/mask")
                if mask != full:
                    writable = [f for f in register.fields if f.writable]
                    ordinary = all(f.swaccess == "rw" and f.hwaccess == "hro" for f in writable)
                    writable_mask = 0
                    for field in writable:
                        writable_mask |= field.mask
                    if mask & ~writable_mask:
                        raise ValueError(f"{name}: mask includes non-writable bits")
                    if mask == writable_mask and ordinary:
                        value &= mask
                    else:
                        if not ordinary or any(f.swaccess not in {"rw", "ro"} for f in register.fields):
                            raise ValueError(f"{name}: unsafe masked write")
                        current = await driver.read(register.offset, at_edge=at_edge)
                        value = ((current & ~mask) | (value & mask)) & writable_mask
                        at_edge = False
                await driver.write(register.offset, value, at_edge=at_edge)
                self.applied += 1
                self.artifacts.event("csr_write", register=name, address=register.offset,
                                     value=value, mask=mask, phase=self.phase)
            finally:
                driver.busy = False


    async def write(self, interface: str, register: str | int | None = None,
                    value: int | None = None, *, mask: int | None = None):
        """Write a register path and value; also accept the legacy bank/name/value form."""
        name, value = self._csr_operand(interface, register, value)
        await self.csr(name, value, mask)

    async def read(self, interface: str, register: str | None = None) -> int:
        """Read a register path, or a legacy bank/name pair, from the DUT."""
        return await self.csr(self._csr_name(interface, register))

    async def check(self, interface: str, register: str | int | None = None,
                    expected: int | None = None, *, mask: int | None = None):
        """Check a sequential CSR checkpoint through the same master."""
        name, expected = self._csr_operand(interface, register, expected)
        actual = await self.read(name)
        self.scoreboard.compare(name, actual, expected, mask=mask)

    async def poll(self, interface: str, register: str | int | None = None,
                   expected: int | None = None, *, mask: int | None = None,
                   timeout_cycles: int = 100):
        """Poll a real CSR with a bound in its physical bus clock cycles."""
        from cocotb.triggers import with_timeout
        name, expected = self._csr_operand(interface, register, expected)
        domain, _, _ = self.register(name)
        async def condition():
            """Repeat real reads until the expected masked value is observed."""
            while True:
                value = await self.read(name)
                if (value if mask is None else value & mask) == (expected if mask is None else expected & mask):
                    self.scoreboard.compare(name, value, expected, mask=mask)
                    return
        if timeout_cycles <= 0:
            raise ValueError("poll requires positive timeout_cycles")
        await with_timeout(condition(), timeout_cycles * self.clocks[self.csr_clocks[domain]][0], "ps")

    @staticmethod
    def _csr_name(interface: str, register: str | None) -> str:
        """Normalize the legacy split name at the public API boundary."""
        if register is None:
            name = interface
        else:
            if not isinstance(register, str) or not register:
                raise ValueError("CSR register must be a nonempty name")
            name = f"{interface}.{register}" if interface else register
        if not isinstance(name, str) or not name:
            raise ValueError("CSR register must be a nonempty name")
        return name

    @staticmethod
    def _csr_operand(interface: str, register: str | int | None,
                     value: int | None) -> tuple[str, int]:
        """Normalize path/value or bank/name/value without a second execution path."""
        if isinstance(register, str):
            return Testbench._csr_name(interface, register), _value(value, "CSR operand")
        if register is not None and value is not None:
            raise ValueError("pass one CSR operand")
        return Testbench._csr_name(interface, None), _value(
            register if value is None else value, "CSR operand")

    def check_measurement(self, name: str, actual: int, *, minimum: int, maximum: int):
        """Record an observed integer metric and check its inclusive acceptance bounds."""
        if (not isinstance(name, str) or not name.strip()
                or not all(type(value) is int for value in (actual, minimum, maximum))
                or minimum > maximum):
            raise ValueError(f"invalid measurement name or bounds: {name}")
        self.artifacts.event("measurement", name=name, actual=actual,
                                minimum=minimum, maximum=maximum)
        self.scoreboard.compare(f"{name} in [{minimum}, {maximum}] (actual={actual})",
                                   int(minimum <= actual <= maximum), 1)

    async def send(self, interface: str, records=None):
        """Send the planned or dynamic payload and wait for actual acceptance."""
        if interface not in self.sources:
            raise ValueError(f"unknown input interface: {interface}")
        payload = self.inputs[interface] if records is None else tuple(records)
        self.sources[interface].binding.validate_records(self.dut, payload)
        if self.sources[interface].busy:
            raise RuntimeError(f"concurrent source ownership: {interface}")
        self.requested[interface].extend(dict(record) for record in payload)
        for record in payload:
            self.artifacts.record("requested", interface, record)
        self.artifacts.event("send_requested", interface=interface, count=len(payload))
        self.applied += await self.sources[interface].send(payload)

    def expect(self, interface: str, records, *, min_idle_cycles=0, contiguous=False):
        """Arm a checked FIFO block before its stimulus; return its exact ticket."""
        if interface not in self.scenario.expected:
            raise ValueError(f"no checking policy for {interface}")
        frame = StreamExpectation(tuple(records), min_idle_cycles, contiguous)
        self.monitors[interface].binding.validate_records(self.dut, frame.records)
        for record in frame.records:
            self.artifacts.record("expected", interface, record)
        ticket = self.scoreboard.expect(interface, frame)
        self.tickets[interface] = ticket
        return ticket

    async def wait_checked(self, ticket):
        """Wait for the requested FIFO boundary, not for mere source acceptance."""
        if isinstance(ticket, str):
            ticket = self.tickets[ticket]
        interface, count = ticket
        clock = self.monitors[interface].binding.clock
        while self.scoreboard.completed.get(interface, 0) < count:
            await self.wait_cycles(clock, 1)

    def subscribe(self, interface: str):
        """Subscribe before stimulus; each consumer receives an independent observation queue."""
        from cocotb.queue import Queue
        if interface not in self.monitors:
            raise ValueError(f"unknown monitor: {interface}")
        queue = Queue()
        self.observers.setdefault(interface, []).append(queue)
        return queue

    async def receive(self, queue):
        """Await the next actual transaction from a previously subscribed monitor."""
        return await queue.get()

    async def at_cycle(self, clock: str, cycle: int):
        """Wait for a specific functional falling edge, rejecting a missed deadline."""
        from cocotb.utils import get_sim_time
        if clock not in self.cycles or not isinstance(cycle, int) or cycle < 0:
            raise ValueError(f"invalid absolute cycle: {clock}/{cycle}")
        while self.cycles[clock] < cycle:
            await self.cycle_events[clock].wait()
        if (self.cycles[clock] != cycle or self.cycle_time[clock] != int(get_sim_time(unit="ps"))):
            raise RuntimeError(f"missed functional cycle {clock}/{cycle}")

    async def read_at(self, clock: str, cycle: int, interface: str,
                      register: str | None = None) -> int:
        """Initiate one CSR read at its physical master's absolute functional cycle."""
        name = self._csr_name(interface, register)
        domain, _, _ = self.register(name)
        if self.csr_clocks[domain] != clock:
            raise ValueError(f"{name}: timed access requires its physical bus clock")
        await self.at_cycle(clock, cycle)
        return await self.csr(name, at_edge=True)

    async def check_at(self, clock: str, cycle: int, interface: str,
                       register: str | int | None = None, expected: int | None = None, *, mask=None):
        """Compare a timed CSR checkpoint, including the actual protocol response."""
        name, expected = self._csr_operand(interface, register, expected)
        actual = await self.read_at(clock, cycle, name)
        self.scoreboard.compare(name, actual, expected, mask=mask)

    async def write_at(self, clock: str, cycle: int, interface: str,
                       register: str | int | None = None, value: int | None = None, *, mask=None):
        """Start a timed CSR write without silently queuing behind another access."""
        name, value = self._csr_operand(interface, register, value)
        domain, _, _ = self.register(name)
        if self.csr_clocks[domain] != clock:
            raise ValueError(f"{name}: timed access requires its physical bus clock")
        await self.at_cycle(clock, cycle)
        await self.csr(name, value, mask, at_edge=True)

    async def wait_cycles(self, clock: str, cycles: int):
        """Wait for positive active edges of a configured driven or observed clock."""
        from cocotb.triggers import RisingEdge, ReadOnly, Timer
        if clock not in self.clocks or not isinstance(cycles, int) or cycles <= 0:
            raise ValueError(f"invalid clock/cycles: {clock}/{cycles}")
        for _ in range(cycles):
            await RisingEdge(getattr(self.dut, clock))
        await ReadOnly()
        await Timer(1, unit="ps")

    async def drive(self, clock: str, **signals: int):
        """Drive explicit unowned functional signals before a rising edge."""
        from cocotb.triggers import FallingEdge
        if clock not in self.clocks or not set(signals) <= self.input_ports - self.owned_pins:
            raise ValueError(f"invalid or owned drive signals: {sorted(signals)}")
        await FallingEdge(getattr(self.dut, clock))
        self.applied += self.cycle.drive(signals)
        self.artifacts.event("drive", clock=clock, values=signals)

    async def sample(self, clock: str, *signals: str):
        """Observe settled outputs after an active edge."""
        if not set(signals) <= self.outputs:
            raise ValueError(f"invalid observation signals: {signals}")
        await self.wait_cycles(clock, 1)
        return {name: int(getattr(self.dut, name).value) for name in signals}

    async def check_signals(self, clock: str, **expected: int):
        """Compare settled signal-level outputs for non-stream protocols."""
        actual = await self.sample(clock, *expected)
        for name, value in expected.items():
            self.scoreboard.compare(name, actual[name], value)

    async def wait_event(self, clock: str, signal: str, value: int = 1, *, timeout_cycles=1024):
        """Wait for a bounded output event using the declared sampling domain."""
        for _ in range(timeout_cycles):
            actual = await self.sample(clock, signal)
            if actual[signal] == value:
                return
        raise TimeoutError(f"timeout waiting for {signal}={value}")

    async def set_backpressure(self, interface: str, ready: bool):
        """Control the sole ready owner of a bound output sink."""
        if interface not in self.sinks:
            raise ValueError(f"no backpressure capability: {interface}")
        await self.sinks[interface].set_ready(ready)

    async def hold(self, interface: str, cycles: int):
        """Check that valid and every payload field remain stable during a stall."""
        binding = self.monitors[interface].binding
        if not binding.ready or cycles <= 0:
            raise ValueError("hold requires a ready/valid output and positive cycles")
        signals = (binding.valid, *binding.fields.values())
        baseline = None
        for _ in range(cycles):
            actual = await self.sample(binding.clock, *signals)
            self.scoreboard.compare(binding.valid, actual[binding.valid], 1)
            self.scoreboard.compare(binding.ready, int(getattr(self.dut, binding.ready).value), 0)
            if baseline is not None:
                for name in signals:
                    self.scoreboard.compare(name, actual[name], baseline[name])
            baseline = actual

    async def parallel(self, *coroutines):
        """Run native Cocotb tasks, cancelling siblings on error or timeout."""
        import cocotb
        from cocotb.triggers import Combine, Event, First
        failed = Event()
        errors = []
        async def watch(coro):
            """Capture task errors and notify the coordinator immediately."""
            try:
                await coro
            except Exception as exc:
                errors.append(exc)
                failed.set()
        if not coroutines:
            raise ValueError("parallel requires at least one coroutine")
        tasks = [cocotb.start_soon(watch(coro)) for coro in coroutines]
        try:
            await First(Combine(*tasks), failed.wait())
            if errors:
                raise errors[0]
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()

    async def reset(self, selector: str = "all", cycles=5):
        """Reset only at a quiescent boundary; never erase pending comparisons."""
        self.scoreboard.finish()
        if any(driver.busy for driver in (*self.drivers.values(), *self.sources.values())):
            raise RuntimeError("reset conflicts with active transaction")
        await self._reset(selector, cycles)
        self.applied += 1


def TestContext(tb: Testbench) -> Testbench:
    """Compatibility constructor for existing authored testbenches; no wrapper."""
    return tb


class ScenarioRunner:
    """Execute a fresh composition, CONFIG, native sequence and bounded drain."""

    async def run(self, dut, build_tb, scenario: Scenario | None = None):
        """Use real Cocotb scheduling and retain failures and runtime activity."""
        import cocotb
        import importlib.util
        import sys
        from cocotb.triggers import Event, First, Timer, with_timeout
        if scenario is None:
            scenario = load_scenario(Path(os.environ["FLEXSOC_SCENARIOS"]), os.environ["TEST_NAME"],
                                     seed=int(os.environ["FLEXSOC_SEED"]))
        tb = build_tb(dut, scenario)
        tb.monitor_failed = Event()
        module_name = "_flexsoc_runtime_regmap"
        if tb.drivers:
            path = Path(os.environ["FLEXSOC_REGMAP"])
            spec = importlib.util.spec_from_file_location(module_name, path)
            if spec is None or spec.loader is None:
                raise ValueError(f"cannot load register map: {path}")
            tb.regmap = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = tb.regmap
            spec.loader.exec_module(tb.regmap)
        tb.validate()
        output = os.environ.get("FLEXSOC_ARTIFACTS")
        tb.artifacts = RunArtifacts(Path(output) if output else None, tb)
        main = None
        try:
            async def execute():
                """Initialize reset and expectations, then call authored Python directly."""
                await tb.initialize()
                for name, frames in scenario.expected.items():
                    for frame in frames:
                        tb.expect(name, frame.records, min_idle_cycles=frame.min_idle_cycles,
                                   contiguous=frame.contiguous)
                tb.phase = "CONFIG"
                for op in scenario.csr_config:
                    if op.kind == "write":
                        await tb.write(op.name, op.value, mask=op.mask)
                    elif op.kind == "expect":
                        await tb.check(op.name, op.value, mask=op.mask)
                    else:
                        await tb.poll(op.name, op.value, mask=op.mask, timeout_cycles=op.timeout_cycles)
                await Timer(max(period for period, driven in tb.clocks.values() if driven) * 2, unit="ps")
                config_applied, config_checked = tb.applied, tb.scoreboard.executed
                tb.phase = "FUNCTIONAL"
                from cocotb.triggers import FallingEdge
                from cocotb.utils import get_sim_time
                async def tick(signal):
                    """Publish the absolute functional cycle at its writable falling edge."""
                    while True:
                        await FallingEdge(getattr(dut, signal))
                        tb.cycles[signal] += 1
                        tb.cycle_time[signal] = int(get_sim_time(unit="ps"))
                        previous = tb.cycle_events[signal]
                        tb.cycle_events[signal] = Event()
                        previous.set()
                for signal in tb.clocks:
                    tb.cycles[signal] = -1
                    tb.cycle_events[signal] = Event()
                    tb.workers.append(cocotb.start_soon(tick(signal)))
                await scenario.sequence(tb)
                for ticket in tuple(tb.tickets.values()):
                    await tb.wait_checked(ticket)
                # Observe every output for a bounded final window, including extra transfers.
                await Timer(max(period for period, _ in tb.clocks.values()) * scenario.drain_cycles, unit="ps")
                tb.scoreboard.finish()
                if any(tb.requested.values()):
                    raise AssertionError("missing accepted input transfers")
                if tb.applied <= config_applied or tb.scoreboard.executed <= config_checked:
                    raise AssertionError("no functional stimulus or comparison executed")
            main = cocotb.start_soon(execute())
            async def supervised():
                """Race the scenario against monitor failure and preserve the original error."""
                await First(main, tb.monitor_failed.wait())
                if tb.monitor_error is not None:
                    raise tb.monitor_error
                await main
            await with_timeout(supervised(), scenario.timeout_us, "us")
            tb.artifacts.event("complete", status="PASS", scoreboard=tb.scoreboard.metrics())
        except BaseException as exc:
            tb.artifacts.event("complete", status="FAIL", error=str(exc), scoreboard=tb.scoreboard.metrics(),
                               pending={name: len(queue) for name, queue in tb.scoreboard.pending.items()})
            raise
        finally:
            if main is not None and not main.done():
                main.cancel()
            for worker in tb.workers:
                if not worker.done():
                    worker.cancel()
            for clock in tb.clock_workers:
                clock.stop()
            dut._log.info("[TB][INPUTS] applied=%d", tb.applied)
            dut._log.info("[TB][CHECKS] executed=%d failed=%d", tb.scoreboard.executed, tb.scoreboard.failed)
            dut._log.info("[TB][TRANSACTIONS] completed=%d", tb.transactions)
            sys.modules.pop(module_name, None)
