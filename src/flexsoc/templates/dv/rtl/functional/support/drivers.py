"""Native CSR and stream drivers, sinks and passive monitors."""
from __future__ import annotations

from dataclasses import dataclass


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

    def validate_word(self, address: int, value: int, *, address_pin: str, strobe_pin: str) -> int:
        """Validate a full-word CSR request against the actual flattened bus.

        Return its byte count. These drivers are not arbitrary byte-access
        initiators; use the native protocol BFM for such transactions.
        """
        width = self.width
        strobe = self.pin(strobe_pin)
        lanes = len(strobe) if hasattr(strobe, "__len__") else 1
        addr = self.pin(address_pin)
        address_width = len(addr) if hasattr(addr, "__len__") else 1
        if width <= 0 or lanes * 8 != width:
            raise ValueError(f"{self.prefix}: inconsistent CSR data and byte-lane widths")
        if (type(address) is not int or address < 0 or address % lanes
                or address >= (1 << address_width)):
            raise ValueError(f"{self.prefix}: invalid full-word CSR address {address!r}")
        if not isinstance(value, int) or not 0 <= value < (1 << width):
            raise ValueError(f"{self.prefix}: invalid {width}-bit CSR value {value!r}")
        return lanes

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
        lanes = self.validate_word(address, value, address_pin="reg_req_addr", strobe_pin="reg_req_wstrb")
        from cocotb.triggers import FallingEdge, Timer
        if not at_edge:
            await FallingEdge(self.clock)
        self.put(reg_req_valid=1, reg_req_write=int(write), reg_req_addr=address,
                 reg_req_wdata=value, reg_req_wstrb=(1 << lanes) - 1)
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
        lanes = self.validate_word(address, value, address_pin="a_address", strobe_pin="a_mask")
        if lanes & (lanes - 1):
            raise ValueError(f"{self.prefix}: unsupported TL-UL word width {self.width}")
        from cocotb.triggers import FallingEdge, Timer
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
        lanes = self.validate_word(address, 0, address_pin="axi_araddr", strobe_pin="axi_wstrb")
        from cocotb.triggers import with_timeout, FallingEdge
        if not at_edge:
            await FallingEdge(self.clock)
        response = await with_timeout(self.master.read(address, lanes),
                                      256 * self.period_ps, "ps")
        if int(response.resp) != 0 or len(response.data) != lanes:
            raise AssertionError(f"{self.prefix}: AXI-Lite read error at {address:#x}: {response.resp}")
        return int.from_bytes(response.data, "little")

    async def write(self, address: int, value: int, *, at_edge: bool = False):
        """Write a bus word and check the native B response with a bounded wait."""
        lanes = self.validate_word(address, value, address_pin="axi_awaddr", strobe_pin="axi_wstrb")
        from cocotb.triggers import with_timeout, FallingEdge
        if not at_edge:
            await FallingEdge(self.clock)
        response = await with_timeout(self.master.write(address, value.to_bytes(lanes, "little")),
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


def validate_payload(dut, name, fields, records, *, numeric=None):
    """Check logical records against actual simulator pin widths."""
    for record in records:
        if set(record) != set(fields):
            raise ValueError(f"{name}: expected payload fields {sorted(fields)}")
        for field, value in record.items():
            pin = getattr(dut, fields[field])
            width = len(pin) if hasattr(pin, "__len__") else 1
            if numeric and field in numeric:
                if numeric[field]["width"] != width:
                    raise ValueError(f"{name}.{field}: numerical format disagrees with {width}-bit pin")
            elif not isinstance(value, int) or not 0 <= value < 1 << width:
                raise ValueError(f"{name}.{field}: value outside {width}-bit field")


@dataclass(frozen=True, slots=True)
class StreamBinding:
    """Bind logical payload fields to an explicit valid/ready boundary."""

    clock: str
    valid: str
    ready: str | None
    fields: dict[str, str]

    def validate_records(self, dut, records, *, numeric=None):
        """Check raw payloads or explicit numerical output widths against actual pins."""
        validate_payload(dut, self.valid, self.fields, records, numeric=numeric)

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
            resetting = tb.monitor_in_reset(self.binding.clock)
            valid, ready, payload = await self.binding.sample(self.dut, self.period_ps)
            if resetting or tb.monitor_in_reset(self.binding.clock):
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
