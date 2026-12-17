"""Compose the DUT and execute native authored scenarios."""
from __future__ import annotations

import os
from pathlib import Path

from .export import RunArtifacts
from .drivers import (CSRDriver, CycleDriver, StreamBinding, StreamDriver, StreamSink,
                      StreamMonitor, validate_payload)
from .scenario import Scenario, StreamExpectation, _value, load_scenario
from .scoreboard import Scoreboard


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
        self.pin_groups = {}
        self.pin_offsets = {}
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
        self.reset_active = False
        self.reset_clocks = set()
        self.active_drives = set()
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
        if any(pin == signal and low != active_low for _, pin, low in self.resets.values()):
            raise ValueError(f"conflicting reset polarity: {signal}")
        self.resets[name] = (clock, signal, active_low)

    def add_csr(self, name: str, driver: CSRDriver, clock: str):
        """Register exactly one concrete master per physical bus prefix."""
        if name in self.drivers or any(item.prefix == driver.prefix for item in self.drivers.values()):
            raise ValueError(f"duplicate CSR master: {name}")
        if clock not in self.clocks or driver.dut is not self.dut or driver.period_ps != self.clocks[clock][0]:
            raise ValueError(f"invalid CSR clock or DUT binding: {name}")
        from cocotb.triggers import Lock
        self.drivers[name], self.csr_clocks[name] = driver, clock
        self.csr_locks[name] = Lock()

    def add_pins(self, name: str, *, direction: str, clock: str | None, fields: dict[str, str], formats: dict[str, dict]):
        """Bind explicit sampled pin groups; no valid/ready signal is inferred."""
        pins = set(fields.values())
        ports = self.input_ports if direction == "input" else self.outputs
        if (direction not in {"input", "output"} or not fields or len(pins) != len(fields)
                or name in self.pin_groups or name in self.monitors or not pins <= ports
                or (clock not in self.clocks if self.clocks else clock is not None)):
            raise ValueError(f"invalid direct-pin binding: {name}")
        if set(formats) != set(fields):
            raise ValueError(f"incomplete direct-pin formats: {name}")
        for field, pin in fields.items():
            handle = getattr(self.dut, pin)
            width = len(handle) if hasattr(handle, "__len__") else 1
            if formats[field]["width"] != width:
                raise ValueError(f"{name}.{field}: elaborated width differs from Graph; use matching parameters")
        if direction == "input":
            if pins & self.owned_pins:
                raise ValueError(f"conflicting input pin ownership: {name}")
            self.owned_pins.update(pins)
            self.pin_offsets[name] = 0
        self.pin_groups[name] = {"direction": direction, "clock": clock, "fields": dict(fields), "formats": formats}

    def add_stream(self, name: str, *, direction: str, clock: str, valid: str,
                   ready: str | None, fields: dict[str, str]):
        """Bind one functional interface and its independent passive monitor.

        Input streams own valid/data; output streams own ready only when it
        exists. The monitor observes the actual accepted transfers in both cases.
        """
        if direction not in {"input", "output"} or clock not in self.clocks:
            raise ValueError(f"invalid stream direction or clock: {name}")
        if name in self.monitors or name in self.pin_groups:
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
            if name in self.pin_offsets:
                validate_payload(self.dut, name, self.pin_groups[name]["fields"], records)
            elif name in self.sources:
                self.sources[name].binding.validate_records(self.dut, records)
            else:
                raise ValueError(f"unknown source: {name}")
        if any(not self.scenario.inputs.get(name) for name in self.pin_offsets):
            raise ValueError("each direct input group requires planned input records")
        outputs = {name for name, monitor in self.monitors.items() if monitor.output}
        outputs.update(name for name, group in self.pin_groups.items() if group["direction"] == "output")
        if set(self.scenario.expected) | set(self.scenario.ignored_outputs) != outputs:
            raise ValueError("every output stream needs an expected (possibly empty/dynamic) or explicit ignore policy")
        for name, frames in self.scenario.expected.items():
            for frame in frames:
                self.validate_expectation(name, frame)
        if self.scenario.model_vector is not None:
            # Exact vector widths must agree even when every value fits a narrower pin.
            for category in ("inputs", "expected"):
                for name, stream in self.scenario.model_vector.data[category].items():
                    if name not in self.pin_groups:
                        continue
                    for field, fmt in stream["fields"].items():
                        observed = self.pin_groups[name]["formats"][field]
                        if any(fmt[key] != observed[key] for key in ("width", "signed")):
                            raise ValueError(f"{name}.{field}: vector format disagrees with elaborated pin")
        if self.clocks and not any(driven for _, driven in self.clocks.values()):
            raise ValueError("testbench needs a driven simulation clock")
        if not self.clocks and (not self.pin_groups or self.drivers or self.monitors or self.resets):
            raise ValueError("clockless testbench requires explicit direct-pin groups")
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
        if self.clocks:
            await self._reset()
        for sink in self.sinks.values():
            await sink.set_ready(True)

    async def _reset(self, selector: str = "all", cycles: int = 5):
        """Assert selected resets; release shared pins after all associated domains."""
        selected = [item for name, item in self.resets.items() if selector in {"all", name, item[1]}]
        if type(cycles) is not int or cycles <= 0:
            raise ValueError("reset requires positive cycles")
        if not selected and selector != "all":
            raise ValueError(f"unknown reset: {selector}")
        # Shared pins affect every associated clock, even for one selected domain.
        signals = {signal for _, signal, _ in selected}
        selected = [item for item in self.resets.values() if item[1] in signals]
        from cocotb.triggers import FallingEdge, RisingEdge, Timer
        import cocotb
        previous = self.phase
        self.phase = "RESET"
        self.reset_active = True
        self.reset_clocks = (set(self.clocks) if previous == "RESET" else
                             {clock for clock, _, _ in selected})
        tasks = []
        async def hold(clock, signal, active_low):
            """Wait for the requested active edges and a safe release phase."""
            for _ in range(cycles):
                await RisingEdge(getattr(self.dut, clock))
            await FallingEdge(getattr(self.dut, clock))
        try:
            for _, signal, low in selected:
                getattr(self.dut, signal).value = int(not low)
            if self.artifacts:
                self.artifacts.event("reset_assert", selector=selector, cycles=cycles,
                                     clocks=sorted({clock for clock, _, _ in selected}),
                                     signals=sorted(signals))
            tasks = [cocotb.start_soon(hold(*item)) for item in selected]
            for task in tasks:
                await task
            for _, signal, low in selected:
                getattr(self.dut, signal).value = int(low)
            await Timer(max(period for period, driven in self.clocks.values() if driven) * 8, unit="ps")
            if self.artifacts:
                self.artifacts.event("reset", selector=selector, cycles=cycles)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            self.reset_clocks.clear()
            self.reset_active = False
            self.phase = previous

    def _require_no_reset(self):
        """Reject new functional operations while a managed reset is in progress."""
        if self.reset_active:
            raise RuntimeError("functional operation conflicts with active reset")

    def monitor_in_reset(self, clock: str) -> bool:
        """Suppress only affected domains during runtime reset, and all during startup."""
        return clock in self.reset_clocks if self.reset_active else self.phase == "RESET"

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
        self._require_no_reset()
        domain, driver, register = self.register(name)
        from cocotb.utils import get_sim_time
        requested_at = int(get_sim_time(unit="ps"))
        if at_edge and driver.busy:
            raise RuntimeError(f"timed CSR scheduling conflict: {name}")
        async with self.csr_locks[domain]:
            self._require_no_reset()
            if at_edge and int(get_sim_time(unit="ps")) != requested_at:
                raise RuntimeError(f"timed CSR scheduling conflict: {name}")
            driver.busy = True
            try:
                full = (1 << driver.width) - 1
                if value is None:
                    if not register.readable:
                        raise ValueError(f"{name}: not readable")
                    actual = await driver.read(register.offset, at_edge=at_edge)
                    self.artifacts.event("csr_read", register=name, address=register.offset,
                                         value=actual, phase=self.phase, domain=domain,
                                         clock=self.csr_clocks[domain], requested_at_ps=requested_at)
                    return actual
                mask = full if mask is None else mask
                _value(value, "CSR value")
                _value(mask, "CSR mask")
                if value & ~full or mask & ~full or not register.writable:
                    raise ValueError(f"{name}: invalid write access/value/mask")
                requested_value = value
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
                # Record bus completion separately from the request time; the
                # effective datapath configuration boundary belongs to the test.
                self.artifacts.event("csr_write", register=name, address=register.offset,
                                     value=value, mask=mask, phase=self.phase, domain=domain,
                                     clock=self.csr_clocks[domain], requested_at_ps=requested_at,
                                     requested_value=requested_value)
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
        self._require_no_reset()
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

    def validate_expectation(self, interface: str, frame: StreamExpectation):
        """Reuse the numerical/bit comparison contract for both boundary styles."""
        if interface in self.pin_groups:
            if frame.min_idle_cycles or frame.contiguous:
                raise ValueError("direct-pin expectations have no stream gap policy")
            group = self.pin_groups[interface]
            for field, fmt in (frame.numeric or {}).items():
                if any(fmt[key] != group["formats"][field][key] for key in ("width", "signed")):
                    raise ValueError(f"{interface}.{field}: numerical format disagrees with elaborated pin")
            validate_payload(self.dut, interface, group["fields"], frame.records, numeric=frame.numeric)
        else:
            self.monitors[interface].binding.validate_records(self.dut, frame.records, numeric=frame.numeric)

    def expect(self, interface: str, records, *, min_idle_cycles=0, contiguous=False, numeric=None):
        """Arm a checked FIFO block before its stimulus; return its exact ticket."""
        self._require_no_reset()
        if interface not in self.scenario.expected:
            raise ValueError(f"no checking policy for {interface}")
        frame = StreamExpectation(tuple(records), min_idle_cycles, contiguous, {} if numeric is None else numeric)
        self.validate_expectation(interface, frame)
        self.artifacts.expectation(interface, frame, self.scoreboard.registered.get(interface, 0))
        ticket = self.scoreboard.expect(interface, frame)
        self.tickets[interface] = ticket
        return ticket

    async def wait_checked(self, ticket):
        """Wait for the requested FIFO boundary, not for mere source acceptance."""
        if isinstance(ticket, str):
            ticket = self.tickets[ticket]
        interface, count = ticket
        if interface in self.pin_groups:
            if self.scoreboard.completed.get(interface, 0) < count:
                raise AssertionError(f"{interface}: missing explicit pin samples")
            return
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

    async def drive_pins(self, interface: str, record: dict[str, int]):
        """Apply exactly the next planned record and observe the actual pin values.

        Clocked inputs are driven on the falling edge. Clockless inputs are
        driven in the current writable phase. There is no acceptance handshake.
        """
        self._require_no_reset()
        if interface not in self.pin_offsets:
            raise ValueError(f"unknown direct input group: {interface}")
        group = self.pin_groups[interface]
        fields, clock = group["fields"], group["clock"]
        offset = self.pin_offsets[interface]
        planned = self.scenario.inputs[interface]
        if offset >= len(planned) or record != planned[offset]:
            raise AssertionError(f"{interface}: direct input differs from planned record {offset}")
        validate_payload(self.dut, interface, fields, (record,))
        pins = set(fields.values())
        if pins & self.active_drives:
            raise RuntimeError(f"concurrent direct input ownership: {interface}")
        from cocotb.triggers import FallingEdge, ReadOnly, Timer
        self.active_drives.update(pins)
        try:
            if clock is not None:
                await FallingEdge(getattr(self.dut, clock))
            self.artifacts.record("requested", interface, record)
            self.applied += self.cycle.drive({pin: record[field] for field, pin in fields.items()})
            await ReadOnly()
            observed = {field: int(getattr(self.dut, pin).value) for field, pin in fields.items()}
            self.artifacts.record("applied", interface, observed)
            self.artifacts.event("pins_applied", interface=interface, payload=observed)
            if observed != record:
                raise AssertionError(f"{interface}: observed inputs differ from requested pins")
            self.pin_offsets[interface] += 1
            await Timer(1, unit="ps")
        finally:
            self.active_drives.difference_update(pins)

    async def sample_pins(self, interface: str, *, settle_ps: int | None = None):
        """Sample one explicit observation and consume its independent expectation."""
        self._require_no_reset()
        group = self.pin_groups.get(interface)
        if group is None or group["direction"] != "output":
            raise ValueError(f"unknown direct output group: {interface}")
        fields, clock = group["fields"], group["clock"]
        if clock is not None:
            if settle_ps is not None:
                raise ValueError("clocked pin groups sample at an active edge")
            observed = await self.sample(clock, *fields.values())
        else:
            if type(settle_ps) is not int or settle_ps <= 0:
                raise ValueError("clockless sampling requires a positive authored settle_ps")
            from cocotb.triggers import ReadOnly, Timer
            await Timer(settle_ps, unit="ps")
            await ReadOnly()
            observed = {pin: int(getattr(self.dut, pin).value) for pin in fields.values()}
            await Timer(1, unit="ps")
        payload = {field: observed[pin] for field, pin in fields.items()}
        self.artifacts.record("actual", interface, payload)
        self.artifacts.event("output_observed", interface=interface, payload=payload)
        if interface not in self.scenario.ignored_outputs:
            self.scoreboard.observe(interface, payload, 0)
        self.transactions += 1
        return payload

    async def drive(self, clock: str, **signals: int):
        """Drive explicit unowned functional signals before a rising edge."""
        self._require_no_reset()
        pins = set(signals)
        reserved = self.owned_pins | set(self.clocks) | {pin for _, pin, _ in self.resets.values()}
        if clock not in self.clocks or not pins <= self.input_ports - reserved:
            raise ValueError(f"invalid or owned drive signals: {sorted(signals)}")
        if pins & self.active_drives:
            raise RuntimeError(f"concurrent signal ownership: {sorted(pins & self.active_drives)}")
        from cocotb.triggers import FallingEdge
        self.active_drives.update(pins)
        try:
            await FallingEdge(getattr(self.dut, clock))
            self.applied += self.cycle.drive(signals)
            self.artifacts.event("drive", clock=clock, values=signals)
        finally:
            self.active_drives.difference_update(pins)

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
        self._require_no_reset()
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
        self._require_no_reset()
        if not self.clocks:
            raise ValueError("no clock/reset operation is available in this testbench")
        if (self.active_drives or any(self.requested.values()) or
                any(driver.busy for driver in (*self.drivers.values(), *self.sources.values(),
                                                *self.sinks.values()))):
            raise RuntimeError("reset conflicts with active transaction")
        self.scoreboard.finish()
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
                                   contiguous=frame.contiguous, numeric=frame.numeric)
                tb.phase = "CONFIG"
                for op in scenario.csr_config:
                    if op.kind == "write":
                        await tb.write(op.name, op.value, mask=op.mask)
                    elif op.kind == "expect":
                        await tb.check(op.name, op.value, mask=op.mask)
                    else:
                        await tb.poll(op.name, op.value, mask=op.mask, timeout_cycles=op.timeout_cycles)
                if tb.clocks:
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
                if tb.clocks:
                    await Timer(max(period for period, _ in tb.clocks.values()) * scenario.drain_cycles, unit="ps")
                tb.scoreboard.finish()
                if any(offset != len(scenario.inputs[name]) for name, offset in tb.pin_offsets.items()):
                    raise AssertionError("missing planned direct input records")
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
